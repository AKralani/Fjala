"""Opt-in Google GTX requests. Only unprotected source text crosses the network."""
import re
import threading
import time
from collections import defaultdict

import httpx

from .store import db
from .languages import CODES
from .verification import mask, restore

URL = "https://translate.googleapis.com/translate_a/single"
LANGS = {name.lower():code for name,code in CODES.items()}
_lock = threading.Lock()
_next = 0.0


class Unavailable(ValueError):
    """Stop the entire batch on connectivity or rate-limit errors."""


def language(name):
    name = name.strip().lower()
    if name in LANGS:
        return LANGS[name]
    if re.fullmatch(r"[a-z]{2,3}(-[a-z]{2,4})?", name):
        return name
    raise ValueError("Choose a supported source language or enter its Google language code.")


def _cache_lang(lang, target):
    return lang if target == "sq" else f"{lang}>{target}"


def _fetch(client, lang, text, target="sq"):
    global _next
    for delay in (0, 2, 6):
        time.sleep(max(delay, _next-time.monotonic(), 0))
        _next = time.monotonic()+1
        try:
            res = client.get(URL, params=dict(client="gtx",sl=lang,tl=target,dt="t",q=text))
        except httpx.TransportError:
            continue
        if res.status_code in (429,403):
            _next = time.monotonic()+max(60, int(res.headers.get("retry-after","0"))
                                         if res.headers.get("retry-after","").isdigit() else 0)
            raise Unavailable("Google limited requests. Wait before resuming this job.")
        if res.status_code in (500,502,503,504):
            continue
        if not res.is_success:
            raise Unavailable(f"Google GTX returned HTTP {res.status_code}. Check language and connection.")
        try:
            segments = res.json()[0]
            result = "".join(row[0] for row in segments if row and row[0] is not None)
            if result.strip():
                return result.strip()
        except (TypeError, KeyError, IndexError, ValueError):
            pass
        raise Unavailable("Unexpected Google GTX response. Try again later.")
    raise Unavailable("Google GTX is unavailable. Check the connection and resume later.")


def _batch(client, lang, lines, values, target):
    answer = _fetch(client,lang,"\n".join(lines),target).splitlines()
    if len(answer)!=len(lines) or not all(s.strip() for s in answer):
        if len(lines)==1:
            raise Unavailable("Google changed the line layout. Review the source.")
        mid = len(lines)//2
        _batch(client,lang,lines[:mid],values,target)
        _batch(client,lang,lines[mid:],values,target)
        return
    with db() as c:
        for text, result in zip(lines,answer,strict=True):
            values[lang,text] = result.strip()
            c.execute("INSERT OR REPLACE INTO gtx_cache VALUES (?,?,?)",(_cache_lang(lang,target),text,result.strip()))


def translate_many(pairs, target="sq"):
    """Pace and deduplicate requests across editor and batch workers."""
    values = {}
    pending = defaultdict(list)
    with _lock:
        with db() as c:
            for lang,text in dict.fromkeys(pairs):
                if not text or len(text)>1500 or "\n" in text or "\r" in text:
                    raise ValueError("Google GTX accepts up to 1,500 characters per line. Split the source.")
                if lang.lower()==target.lower() or not any(ch.isalpha() for ch in text):
                    values[lang,text] = text
                    continue
                hit=c.execute("SELECT result FROM gtx_cache WHERE lang=? AND source=?",(_cache_lang(lang,target),text)).fetchone()
                if hit:
                    values[lang,text] = hit[0]
                else:
                    pending[lang].append(text)
        if pending:
            if _next-time.monotonic()>2:
                raise Unavailable("Google requested a cooldown. Wait before resuming.")
            with httpx.Client(timeout=25,trust_env=False,follow_redirects=False) as client:
                for lang,lines in pending.items():
                    group=[]
                    for line in lines:
                        if group and len("\n".join(group+[line]))>1500:
                            _batch(client,lang,group,values,target)
                            group=[]
                        group.append(line)
                    if group:
                        _batch(client,lang,group,values,target)
    return values


def translate_window(lang, sentence, before="", after="", target="sq"):
    """Keep only the requested sentence. Context must never seed the line cache."""
    lines = [line for line in (before,sentence,after) if line]
    query = "\n".join(lines)
    if (not sentence or len(query)>1500 or any(len(line.splitlines())!=1 for line in lines)
            or lang.lower()==target.lower()):
        return None
    # Ordinary cache keys never contain line breaks. Separate the position
    # too, since the same window could be used for two different targets.
    key = f"window-v1:{int(bool(before))}\n{query}"
    with _lock:
        with db() as c:
            hit=c.execute("SELECT result FROM gtx_cache WHERE lang=? AND source=?",(_cache_lang(lang,target),key)).fetchone()
        if hit:
            return hit[0]
        if _next-time.monotonic()>2:
            raise Unavailable("Google requested a cooldown. Wait before resuming.")
        with httpx.Client(timeout=25,trust_env=False,follow_redirects=False) as client:
            answer=_fetch(client,lang,query,target).splitlines()
        if len(answer)!=len(lines) or not all(line.strip() for line in answer):
            return None
        result=answer[int(bool(before))].strip()
        with db() as c:
            c.execute("INSERT OR REPLACE INTO gtx_cache VALUES (?,?,?)",(_cache_lang(lang,target),key,result))
        return result


def pieces(text, terms):
    """Separate protected spans and preserve any spaces around them."""
    masked, items = mask(text,terms)
    chunks = re.split(r"(<x\d+/>)",masked)
    return chunks,items


def pending_parts(lang, parts):
    return [(lang,t.strip()) for t in parts[0][::2] if t.strip()]


def assemble(lang, parts, values):
    chunks,items = parts
    translated = list(chunks)
    for i in range(0,len(chunks),2):
        t = chunks[i]
        if t.strip():
            translated[i] = t[:len(t)-len(t.lstrip())]+values[lang,t.strip()]+t[len(t.rstrip()):]
    return restore("".join(translated), items)
