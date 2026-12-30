"""Optional second pass. Leave baseline translations exportable while it runs."""
import json

from . import gtx, sentence
from .files import Document
from .hybrid import judge
from .providers import local_model, provider
from .schema import Mapping, Request
from .store import db, dump, glossary
from .verification import checks, mask


def schedule(c,job,doc):
    c.executemany("INSERT INTO sentence_queue(job,idx,size) VALUES(?,?,?)",
                  ((job,i,size) for i,size in sentence.plan(doc)))


def copy_job(job):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        old=c.execute("SELECT name,data,mapping FROM jobs WHERE id=? AND state='Finished'",(job,)).fetchone()
        if not old or not old[0].lower().endswith(".srt"):
            raise ValueError("Select a finished GTX subtitle job.")
        mapping=Mapping.model_validate_json(old[2])
        if mapping.settings.mode!="Google GTX" or mapping.contextual:
            raise ValueError("Choose a standard GTX job for a contextual copy.")
        if c.execute("SELECT 1 FROM entries WHERE job=? AND result IS NULL",(job,)).fetchone():
            raise ValueError("Finish all translations before creating a contextual copy.")
        mapping.contextual=True
        new=c.execute("INSERT INTO jobs(name,data,mapping,state) VALUES (?,?,?,'Paused')",
                      (old[0][:-4]+".contextual.srt",old[1],mapping.model_dump_json())).lastrowid
        c.execute("INSERT INTO entries(job,idx,input,result) SELECT ?,idx,input,result FROM entries WHERE job=?",
                  (new,job))
        schedule(c,new,Document(old[0],old[1]))
        if not c.execute("SELECT 1 FROM sentence_queue WHERE job=?",(new,)).fetchone():
            raise ValueError("No complete split sentences found in this file.")
    return new


def prepare(rows,start,size,terms,target="sq"):
    indices=range(start,start+size)
    if any(i not in rows or not rows[i][1] for i in indices):
        return
    results=[json.loads(rows[i][1]) for i in indices]
    if any(r.get("memory") or not r.get("candidates") or "contextGroup" in r for r in results):
        return
    data=[rows[i][0] for i in indices]
    sources=[a["primary"]["text"] for a in data]
    pieces=[sentence.plain(s,terms) for s in sources]
    full=" ".join(pieces)
    if not all(pieces) or mask(full,terms)[1]:
        return
    def neighbor(i,edge):
        if i not in rows or not rows[i][1]:
            return ""
        a,raw=rows[i]
        if json.loads(raw).get("memory"):
            return ""
        x,y=a.get("cue",""),edge.get("cue","")
        if x.isdecimal() and y.isdecimal() and abs(int(x)-int(y))!=1:
            return ""
        return sentence.plain(a["primary"]["text"],terms)

    before,after=neighbor(start-1,data[0]),neighbor(start+size,data[-1])
    lang=gtx.language(data[0]["primary"]["language"])
    translated=gtx.translate_window(lang,full,before,after,target)
    if not translated:
        return
    drafts=[r["candidates"][0]["translation"] for r in results]
    split=sentence.redistribute(translated,sources,drafts,terms,target)
    if not split:
        return
    parts,anchored=split
    current=[r["translation"] for r in results]
    if parts==current:
        return
    manual=not anchored or any("override" in r or "beforeEdit" in r or r.get("reviewed") for r in results)
    cues=[str(a.get("cue",i+1)) for a,i in zip(data,indices)]
    group=dict(cues=cues,source=full,translation=translated,manual=manual)
    for r,source,part in zip(results,sources,parts,strict=True):
        r["contextGroup"]=group
        r["candidates"].append(dict(language="Contextual",contextual=True,eligible=True,
                                     source=source,translation=part))
    record=dict(originals=pieces,previous=before,following=after,choices={"1":current,"2":parts})
    relevant=[t for t in terms if t["kind"]=="Rule" or t["source"].casefold() in full.casefold()]
    if relevant:
        record["glossary"]=relevant
    return results,None if manual else record


def step(job,settings):
    with db() as c:
        pending=c.execute("SELECT idx,size FROM sentence_queue WHERE job=? ORDER BY idx LIMIT 5",
                          (job,)).fetchall()
        if not pending:
            return False
        rows={}
        for start,size in pending:
            for i,raw,result in c.execute("SELECT idx,input,result FROM entries WHERE job=? AND idx BETWEEN ? AND ?",
                                          (job,start-1,start+size)):
                rows[i]=(json.loads(raw),result)
    try:
        if settings.mode!="Google GTX" or not local_model(settings.model):
            raise ValueError("Select a local GTX judge.")
        provider(settings)
        terms=glossary(settings.target)
        work={}
        records={}
        for start,size in pending:
            prepared=prepare(rows,start,size,terms,settings.code)
            if prepared:
                results,record=prepared
                work[start]=results
                if record:
                    records[str(start+1)]=record
        answers=judge(settings.model_copy(update={"temperature":0}),records,linked=True) if records else {}
    except (ValueError,KeyError,TypeError,IndexError) as exc:
        with db() as c:
            c.execute("UPDATE sentence_queue SET error=? WHERE job=? AND idx=?",
                      (str(exc) if isinstance(exc,ValueError) else "Check the local judge.",job,pending[0][0]))
            c.execute("UPDATE jobs SET state='Paused' WHERE id=?",(job,))
        return True
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        for start,results in work.items():
            # A concurrent manual edit takes priority over this entire decision.
            indices=range(start,start+len(results))
            if any(c.execute("SELECT result FROM entries WHERE job=? AND idx=?",(job,i)).fetchone()[0]
                   !=rows[i][1] for i in indices):
                continue
            answer=answers.get(str(start+1),"")
            for i,r in zip(indices,results):
                if answer.startswith("2"):
                    r.pop("diagnosis",None)
                    r["originalPick"]=r["selected"]
                    r["selected"]=len(r["candidates"])-1
                    r["translation"]=r["candidates"][-1]["translation"]
                    req=Request(settings=settings,**rows[i][0])
                    relevant=[t for t in terms if t["kind"]=="Rule" or
                              t["source"].casefold() in req.primary.text.casefold()]
                    r["review"]=checks(req,r["translation"],relevant)
                    r["flagged"]=False
                if answer.endswith("!"):
                    r["flagged"]=True
                    r["review"].append(dict(type="conflicts",text="Check the split sentence in context."))
                c.execute("UPDATE entries SET result=? WHERE job=? AND idx=?",(dump(r),job,i))
        c.executemany("DELETE FROM sentence_queue WHERE job=? AND idx=?",((job,i) for i,_ in pending))
    return True
