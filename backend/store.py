import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


@contextmanager
def db():
    path = Path(os.getenv("FJALA_DB", "data/fjala.sqlite3"))
    path.parent.mkdir(exist_ok=True, parents=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def setup():
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS terms(id INTEGER PRIMARY KEY, data TEXT);
        CREATE TABLE IF NOT EXISTS memory(key TEXT PRIMARY KEY, translation TEXT, source TEXT);
        CREATE TABLE IF NOT EXISTS gtx_cache(lang TEXT, source TEXT, result TEXT, PRIMARY KEY(lang,source));
        CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, data TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, name TEXT, data BLOB, mapping TEXT, state TEXT);
        CREATE TABLE IF NOT EXISTS entries(job INTEGER, idx INTEGER, input TEXT, result TEXT, error TEXT,
                                          PRIMARY KEY(job,idx));
        CREATE TABLE IF NOT EXISTS drafts(job INTEGER, idx INTEGER, text TEXT NOT NULL,
                                         PRIMARY KEY(job,idx));
        CREATE TABLE IF NOT EXISTS sentence_queue(job INTEGER, idx INTEGER, size INTEGER, error TEXT,
                                                 PRIMARY KEY(job,idx));
        UPDATE jobs SET state='Paused' WHERE state IN ('Running','Stopping');
        """)


def glossary(language: str = "Albanian"):
    with db() as c:
        rows = [(r[0], json.loads(r[1])) for r in c.execute("SELECT * FROM terms ORDER BY id DESC")]
        return [dict(id=i, **term) for i,term in rows if term.get("language","Albanian")==language]


def context(req):
    terms = [{k: v for k, v in term.items() if k not in ("id","language")} for term in glossary(req.settings.target)
             if term["kind"] == "Rule" or term["source"].casefold() in req.primary.text.casefold()]
    fields = [req.primary.model_dump(), [s.model_dump() for s in req.sources()], req.settings.style, terms]
    # Old keys have four elements and always refer to Albanian.
    if req.settings.target != "Albanian":
        fields.append(req.settings.target)
    key = dump(fields)
    return key, terms
