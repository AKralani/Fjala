"""Conservative SRT sentence detection and layout-preserving redistribution."""
import re
from difflib import SequenceMatcher
from functools import lru_cache

from .subtitle_review import layout
from .subtitles import times
from .verification import mask

MAX_CUES = 4


def plain(text, terms=()):
    lines=layout(text)
    if len(lines)>2:
        return ""
    for prefix,body,_ in lines:
        if (re.search(r"[-–—]\s*$",prefix) or not body.strip()
                or re.search(r"[♪♫]|\s[-–—]\s",body) or mask(body,terms)[1]):
            return ""
    value=" ".join(body for _,body,_ in lines)
    return value if len(value)<=220 and any(ch.isalpha() for ch in value) else ""


def plan(doc):
    """Disjoint complete sentences only. Don't merge across cuts or numbering gaps."""
    timing=times(doc)
    texts=[plain(row["text"]) for row in doc.rows]
    def continues(i):
        a,b=texts[i:i+2]
        x,y=doc.rows[i]["id"],doc.rows[i+1]["id"]
        gap=timing[i+1][0]-timing[i][1]
        return (a and b and -100<=gap<=900 and
                (not (x.isdecimal() and y.isdecimal()) or int(y)==int(x)+1)
                and re.search(r"[\w,;:]$",a)
                and (b[0].islower() or b[0] in '"“‘«' or b.startswith(("I ","I'","I’"))))

    start=0
    for end,text in enumerate(texts):
        if end+1<len(texts) and continues(end):
            continue
        size=end-start+1
        if 2<=size<=MAX_CUES and re.search(r'[.!?]["”’»\x27]*$',text) and not text.endswith("..."):
            yield start,size
        start=end+1


def tokens(text):
    return re.findall(r"\w+",text.casefold())


def redistribute(sentence, originals, drafts, terms, code='sq'):
    """Partition in order, using draft word matches and punctuation as anchors.

    Every target word must survive exactly once. Weak boundaries are manual only.
    """
    words=sentence.split()
    bases=[layout(s) for s in originals]
    minimum=[len(b) for b in bases]
    if (len(words)<sum(minimum) or len(words)>120 or mask(sentence,terms)[1]
            or not 0.38<=len(sentence)/max(1,sum(map(len,drafts)))<=2.1):
        return None
    refs=[tokens(s) for s in drafts]
    lengths=[max(1,len(s)) for s in refs]
    src=[plain(s,terms) for s in originals]
    if not all(src):
        return None

    @lru_cache(None)
    def best(i,start):
        if i==len(src):
            return (0,[],True) if start==len(words) else None
        expected=len(words)*lengths[i]/sum(lengths)
        ends=([len(words)] if i==len(src)-1 else
              range(start+minimum[i], len(words)-sum(minimum[i+1:])+1))
        winner=None
        for end in ends:
            if not max(minimum[i],expected*.4)<=end-start<=expected*1.85+1:
                continue
            chunk=" ".join(words[start:end])
            if re.findall(r"\d+",chunk)!=re.findall(r"\d+",src[i]):
                continue
            target=tokens(chunk)
            if not target or re.match(r"[-–—]",chunk):
                continue
            # Only allow a quote or comma to anchor the same side of a break.
            quoted=lambda s:s.startswith(('"',"“","«","‘"))
            if i and quoted(src[i])!=quoted(chunk):
                continue
            rest=best(i+1,end)
            if not rest:
                continue
            match=SequenceMatcher(None,refs[i],target,autojunk=False)
            score=rest[0]+3*match.ratio()-abs(end-start-expected)/expected
            if target==refs[i] and len(target)>=2:
                score+=1
            punctuation=src[i].endswith((",",";",":"))
            if i+1<len(src):
                if code=='sq' and target[-1] in {"që","dhe","u","e","të","në","me","për","nga","se","një","te"}:
                    score-=1.4
                if chunk.endswith((".","!","?")):
                    continue
                if chunk.endswith((",",";",":")):
                    score+=1.2 if punctuation else .2
                elif punctuation:
                    score-=.8
            anchor=any(len(w)>=3 for w in set(refs[i]) & set(target))
            anchored=anchor or match.ratio()>=.55 or (i and quoted(chunk))
            if not winner or score>winner[0]:
                winner=(score,[words[start:end]]+rest[1],bool(anchored and rest[2]))
        return winner

    split=best(0,0)
    if not split:
        return None
    result=[]
    for source,base,part in zip(originals,bases,split[1],strict=True):
        lines=[" ".join(part)]
        if len(base)==2:
            cut=min(range(1,len(part)),key=lambda n:abs(len(" ".join(part[:n]))-len(lines[0])/2))
            lines=[" ".join(part[:cut])," ".join(part[cut:])]
        value="".join(p+t+e for (p,_,e),t in zip(base,lines,strict=True))
        if mask(value,terms)[1]!=mask(source,terms)[1] or plain(value,terms)!=" ".join(part):
            return None
        result.append(value)
    return result,split[2]
