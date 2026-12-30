import json
import logging
from concurrent.futures import ThreadPoolExecutor

from .engine import translate
from .files import aligned
from .schema import Request, Mapping
from .store import db, dump
from .subtitle_review import verify_block
from .hybrid import translate_group
from .providers import batch_job
from .gtx import Unavailable
from . import contextual

workers = ThreadPoolExecutor(max_workers=1)


def create(docs, raw, mapping):
    with db() as c:
        job = c.execute("INSERT INTO jobs(name,data,mapping,state) VALUES (?,?,?,'Paused')",
                        (docs[0].name, raw, mapping.model_dump_json())).lastrowid
        rows = ((job, i, dump(dict(data, cue=docs[0].rows[i]["id"]) if docs[0].ext==".srt" else data))
                for i, data in aligned(docs, mapping))
        count = c.executemany("INSERT INTO entries(job,idx,input) VALUES(?,?,?)", rows).rowcount
        if not count:
            raise ValueError("No text in the selected field.")
        if mapping.contextual:
            if mapping.settings.mode!="Google GTX" or docs[0].ext!=".srt":
                raise ValueError("Contextual translation requires Google GTX and SRT subtitles.")
            contextual.schedule(c,job,docs[0])
    return job


def verify_copy(job, settings, drafts=None):
    """Start a separate review job. Leave the completed run and original file alone."""
    if settings.provider != "llama.cpp" or not settings.verifier or settings.verifier==settings.model:
        raise ValueError("Select a verification model in the local llama.cpp settings.")
    with db() as c:
        old = c.execute("SELECT name,data,mapping FROM jobs WHERE id=? AND state='Finished'", (job,)).fetchone()
        if not old or not old[0].lower().endswith(".srt"):
            raise ValueError("Select a completed subtitle job.")
        mapping = Mapping.model_validate_json(old[2])
        if settings.target != mapping.settings.target:
            raise ValueError("Use the original target language when verifying a copy.")
        mapping.settings = settings.model_copy(update={"mode":"Balanced"})
        name = old[0][:-4] + ".verified.srt"
        new = c.execute("INSERT INTO jobs(name,data,mapping,state) VALUES(?,?,?,'Paused')",
                        (name,old[1],mapping.model_dump_json())).lastrowid
        for i,data,res in c.execute("SELECT idx,input,result FROM entries WHERE job=? ORDER BY idx",(job,)):
            text = json.loads(res)["translation"] if res else ""
            if drafts is not None:
                item = drafts[i]
                if item["index"] != i or item["source"] != json.loads(data)["primary"]["text"]:
                    raise ValueError("Archived cue differs from original")
                text = item["result"]["translation"] if item["result"] else ""
            c.execute("INSERT INTO entries(job,idx,input) VALUES(?,?,?)",(new,i,data))
            c.execute("INSERT INTO drafts VALUES(?,?,?)",(new,i,text))
    return new


def save_review(job, settings, rows):
    try:
        outputs = verify_block(settings,rows)
    except (OverflowError,ValueError) as exc:
        if len(rows)>1 and not str(exc).startswith(("Cannot reach","Local server","Model timed out")):
            split = len(rows)//2
            save_review(job,settings,rows[:split])
            save_review(job,settings,rows[split:])
            return
        outputs = [exc]*len(rows)
    if len(rows)>1:
        # A line can be swallowed by an adjacent line in the group. Recheck just
        # that cue, keeping the validated results and order of its neighbors.
        for k,result in enumerate(outputs):
            if isinstance(result,ValueError) and str(result).startswith(("Invalid dialogue","Missing dialogue")):
                try:
                    outputs[k] = verify_block(settings,[rows[k]])[0]
                except ValueError as exc:
                    outputs[k] = exc
    with db() as c:
        for (i,_,_),result in zip(rows,outputs,strict=True):
            failure = isinstance(result,Exception)
            c.execute("UPDATE entries SET result=?,error=? WHERE job=? AND idx=?",
                      (None if failure else dump(result), str(result) if failure else None, job, i))


def adjacent_text(job, index, cue, step):
    """Read only the neighboring primary line, including across batch boundaries."""
    with db() as c:
        row = c.execute("SELECT input FROM entries WHERE job=? AND idx=?",
                        (job,index+step)).fetchone()
    if not row:
        return ""
    neighbor = json.loads(row[0])
    other = str(neighbor.get("cue",""))
    if cue.isdigit() and other.isdigit() and int(other)!=int(cue)+step:
        return ""
    return neighbor["primary"]["text"]


def hybrid_step(job,settings,block,subtitle):
    group=[]
    last=None
    for idx,raw in block:
        data=json.loads(raw)
        cue=str(data.get("cue",""))
        if subtitle and group and (idx!=group[-1][0]+1 or
                (last is not None and cue.isdigit() and int(cue)!=last+1)):
            break
        last=int(cue) if cue.isdigit() else None
        group.append((idx,Request(settings=settings,**data)))
    edges = {}
    if subtitle:
        first_cue=str(json.loads(block[0][1]).get("cue",""))
        last_cue=str(json.loads(block[len(group)-1][1]).get("cue",""))
        edges["previous"]=adjacent_text(job,group[0][0],first_cue,-1)
        edges["following"]=adjacent_text(job,group[-1][0],last_cue,1)
    try:
        results=translate_group([r for _,r in group],subtitle,**edges)
    except Unavailable as exc:
        with db() as c:
            c.execute("UPDATE entries SET error=? WHERE job=? AND idx=?",
                      ("GTX paused. "+str(exc),job,group[0][0]))
            c.execute("UPDATE jobs SET state='Paused' WHERE id=?",(job,))
        return False
    except ValueError as exc:
        if len(group)>1:
            return hybrid_step(job,settings,block[:1],subtitle)
        with db() as c:
            c.execute("UPDATE entries SET error=? WHERE job=? AND idx=?",(str(exc),job,group[0][0]))
        return True
    with db() as c:
        c.executemany("UPDATE entries SET result=?,error=NULL WHERE job=? AND idx=?",
                      ((dump(result),job,idx) for (idx,_),result in zip(group,results,strict=True)))
    return True


def run(job):
    token=batch_job.set(job)
    try:
        with db() as c:
            mapping, name = c.execute("SELECT mapping,name FROM jobs WHERE id=?", (job,)).fetchone()
            config = Mapping.model_validate_json(mapping)
            settings = config.settings
            use_context = config.contextual and settings.mode=="Google GTX" and name.lower().endswith(".srt")
            staged = (settings.provider=="llama.cpp" and name.lower().endswith(".srt") and
                      settings.mode=="Balanced" and settings.verifier and settings.verifier!=settings.model)
        first_pass = bool(staged)
        last = -1
        while True:
            with db() as c:
                if c.execute("SELECT state FROM jobs WHERE id=?", (job,)).fetchone()[0] != "Running":
                    c.execute("UPDATE jobs SET state='Paused' WHERE id=?", (job,))
                    return
                if settings.mode=="Google GTX":
                    block=c.execute("SELECT idx,input FROM entries WHERE job=? AND result IS NULL "
                                    "AND error IS NULL ORDER BY idx LIMIT ?",
                                    (job,settings.review_group_size if name.lower().endswith(".srt") else 1)).fetchall()
                elif staged and not first_pass:
                    block = c.execute("SELECT e.idx,e.input,d.text FROM entries e JOIN drafts d USING(job,idx) "
                                      "WHERE e.job=? AND e.result IS NULL AND e.error IS NULL ORDER BY e.idx LIMIT ?",
                                      (job, settings.review_group_size)).fetchall()
                else:
                    block = c.execute("SELECT e.idx,e.input FROM entries e WHERE e.job=? AND e.idx>? "
                                      "AND e.result IS NULL AND e.error IS NULL AND (?=0 OR NOT EXISTS "
                                      "(SELECT 1 FROM drafts d WHERE d.job=e.job AND d.idx=e.idx)) "
                                      "ORDER BY e.idx LIMIT 1",(job,last,int(first_pass))).fetchall()
                if not block and first_pass:
                    first_pass = False
                    continue
                if not block:
                    if use_context and contextual.step(job,settings):
                        continue
                    c.execute("UPDATE jobs SET state='Finished' WHERE id=?", (job,))
                    return
            if settings.mode=="Google GTX":
                if not hybrid_step(job,settings,block,name.lower().endswith(".srt")):
                    return
                continue
            if staged and not first_pass:
                save_review(job,settings,block)
                continue
            row = block[0]
            last = row[0]
            try:
                config = settings.model_copy(update={"mode":"Fast"}) if staged else settings
                output = translate(Request(settings=config, **json.loads(row[1])), record=False)
                if staged and not output["memory"]:
                    with db() as c:
                        c.execute("INSERT INTO drafts VALUES(?,?,?)",(job,last,output["translation"]))
                    continue
                result = dump(output)
                error = None
            except Exception as exc:
                logging.warning("Job %s entry %s failed (%s)", job, last, type(exc).__name__)
                result = None
                error = str(exc) if isinstance(exc, ValueError) else "Model response failed. Check server settings."
            with db() as c:
                c.execute("UPDATE entries SET result=?, error=? WHERE job=? AND idx=?", (result, error, job, last))
    except Exception:
        logging.exception("Batch %s interrupted", job)
        with db() as c:
            c.execute("UPDATE jobs SET state='Paused' WHERE id=?", (job,))
    finally:
        batch_job.reset(token)


def control(job, action, settings=None):
    with db() as c:
        if action == "cancel":
            c.execute("UPDATE jobs SET state='Stopping' WHERE id=? AND state='Running'", (job,))
            return
        if action not in ("resume", "retry"):
            raise ValueError("Unknown action.")
        if not c.execute("UPDATE jobs SET state='Running' WHERE id=? AND state IN ('Paused','Finished')", (job,)).rowcount:
            raise ValueError("Job is already active or missing.")
        c.execute("UPDATE entries SET error=NULL WHERE job=? AND error LIKE 'GTX paused.%'",(job,))
        c.execute("UPDATE sentence_queue SET error=NULL WHERE job=?",(job,))
        if action == "retry":
            c.execute("UPDATE entries SET error=NULL WHERE job=? AND error IS NOT NULL", (job,))
            if settings:
                mapping = Mapping.model_validate_json(c.execute("SELECT mapping FROM jobs WHERE id=?", (job,)).fetchone()[0])
                if mapping.contextual and settings.mode!="Google GTX":
                    raise ValueError("Choose Google GTX before retrying this contextual job.")
                if settings.target != mapping.settings.target:
                    raise ValueError('Retry with the original target language to avoid mixing outputs.')
                mapping.settings = settings
                c.execute("UPDATE jobs SET mapping=? WHERE id=?", (mapping.model_dump_json(), job))
    workers.submit(run, job)
