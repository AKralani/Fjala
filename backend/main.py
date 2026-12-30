import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import jobs, entry_edits, contextual, diagnosis
from . import model_manager
from .engine import translate
from .files import Document
from .providers import provider, priority, local_model, inference_status, endpoint
from . import catalog
from .schema import Connection, Request, Term, Approval, Mapping, Settings
from .store import setup, db, dump, context, glossary
from .verification import mask


@asynccontextmanager
async def lifespan(app):
    setup()
    yield


app = FastAPI(title="Fjala",version="0.1.0-beta.1",lifespan=lifespan, docs_url=None, redoc_url=None)
app.include_router(model_manager.api)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def same_origin(request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        return Response(status_code=403)
    return await call_next(request)


@app.exception_handler(ValueError)
async def bad_input(request, exc):
    return JSONResponse({"detail": str(exc)[:400]}, status_code=400)


@app.post("/api/models")
def models(config: Connection):
    if (catalog.router.managed and not catalog.router.active and not catalog.router.error
            and endpoint(config)==catalog.URL+"/v1"):
        return []
    try:
        return sorted(filter(local_model, provider(config).discover()), key=priority)
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Unsupported model list. Enter a local model ID manually.") from exc


@app.post("/api/translate")
def translate_text(req: Request):
    return translate(req)


@app.get("/api/history")
def history():
    with db() as c:
        return [dict(id=r[0], created=r[2], **json.loads(r[1]))
                for r in c.execute("SELECT * FROM history ORDER BY id DESC LIMIT 200")]


app.get("/api/terms")(glossary)


@app.post("/api/terms")
def add(term: Term):
    if not term.source.strip() or term.kind == "Preferred" and not term.target.strip():
        raise ValueError("Enter the term and its preferred translation.")
    with db() as c:
        c.execute("INSERT INTO terms(data) VALUES (?)", (term.model_dump_json(),))


@app.post("/api/memory")
def approve(entry: Approval):
    key, terms = context(entry.request)
    text = entry.request.primary.text
    if not entry.translation.strip() or mask(text, terms)[1] != mask(entry.translation, terms)[1]:
        raise ValueError("Keep all protected names, line breaks, tags and placeholders before approving.")
    with db() as c:
        c.execute("INSERT OR REPLACE INTO memory VALUES (?,?,?)", (key, entry.translation, text))


@app.get("/api/memory")
def memory():
    with db() as c:
        return [dict(r) for r in c.execute("""
            SELECT rowid AS id,source,translation,coalesce(json_extract(key,'$[4]'),'Albanian') AS language
            FROM memory ORDER BY rowid DESC""")]


@app.delete("/api/{table}/{item}")
def delete(table: str, item: int):
    if table not in ("terms", "history", "memory", "jobs"):
        raise ValueError("Unknown collection.")
    with db() as c:
        if table == "jobs":
            if not c.execute("DELETE FROM jobs WHERE id=? AND state IN ('Paused','Finished')", (item,)).rowcount:
                raise ValueError("Stop the batch before deleting.")
            c.execute("DELETE FROM entries WHERE job=?", (item,))
            c.execute("DELETE FROM drafts WHERE job=?", (item,))
            c.execute("DELETE FROM sentence_queue WHERE job=?", (item,))
        else:
            c.execute(f"DELETE FROM {table} WHERE rowid=?", (item,))


def parse(name, raw):
    try:
        return Document(name, raw)
    except Exception as exc:
        logging.warning("File parse failed: %s", type(exc).__name__)
        raise ValueError("Could not read file. Check encoding, format, and unique column headers.") from exc


@app.post("/api/inspect")
def inspect(files: list[UploadFile] = File()):
    return [parse(f.filename, f.file.read()).info() for f in files]


@app.post("/api/jobs")
def start(files: list[UploadFile] = File(), mapping: str = Form()):
    opts = Mapping.model_validate_json(mapping)
    raw = files[0].file.read()
    docs = [parse(files[0].filename, raw)] + [parse(f.filename, f.file.read()) for f in files[1:]]
    job = jobs.create(docs, raw, opts)
    jobs.control(job, "resume")
    return job


@app.get("/api/jobs")
def listing():
    with db() as c:
        return [dict(r,inference=inference_status(r["id"])) for r in c.execute("""
            SELECT j.id,j.name,j.state,coalesce(json_extract(j.mapping,'$.settings.target'),'Albanian') AS target,json_extract(j.mapping,'$.settings.mode') AS mode,
            count(*) AS total,count(e.result) AS done,
            count(CASE WHEN e.error NOT LIKE 'GTX paused.%' THEN 1 END) AS failed,
            max(CASE WHEN e.error LIKE 'GTX paused.%' THEN e.error END) AS pauseReason,
            (SELECT count(*) FROM drafts d WHERE d.job=j.id) AS drafted,
            json_extract(j.mapping,'$.contextual') AS contextual,
            (SELECT count(*) FROM sentence_queue q WHERE q.job=j.id) AS pendingSentences,
            (SELECT max(q.error) FROM sentence_queue q WHERE q.job=j.id) AS sentenceError,
            max(CASE WHEN e.error NOT LIKE 'GTX paused.%' THEN e.error END) AS error FROM jobs j JOIN entries e ON j.id=e.job
            GROUP BY j.id ORDER BY j.id DESC""")]


@app.get("/api/jobs/{job}/entries")
def entries(job: int, offset: int = 0, limit: int = Query(50,ge=1,le=2000)):
    with db() as c:
        return [dict(index=r[0], cue=json.loads(r[1]).get("cue"), source=json.loads(r[1])["primary"]["text"],
                     result=json.loads(r[2]) if r[2] else None, error=r[3])
                for r in c.execute("SELECT idx,input,result,error FROM entries WHERE job=? ORDER BY idx LIMIT ? OFFSET ?",
                                   (job, limit, offset))]


@app.post("/api/jobs/{job}/entries/edit")
def edit_entries(job:int, edits:list[entry_edits.Edit]):
    return entry_edits.save(job,edits)


@app.post("/api/jobs/{job}/entries/review")
def review_entries(job:int, request:diagnosis.ReviewRequest):
    return diagnosis.review(job,request)


@app.post("/api/jobs/{job}/entries/{idx}/select/{choice}")
def choose(job:int,idx:int,choice:int):
    return entry_edits.save(job,[entry_edits.Edit(index=idx,expected="")],choice)[idx]


@app.post("/api/jobs/{job}/{action}")
def control(job: int, action: str, settings: Settings | None = None):
    if action=="contextual":
        new=contextual.copy_job(job)
        jobs.control(new,"resume")
        return new
    if action == "verify" and settings:
        new = jobs.verify_copy(job, settings)
        jobs.control(new, "resume")
        return new
    jobs.control(job, action, settings)


@app.get("/api/jobs/{job}/export")
def export(job: int):
    with db() as c:
        r = c.execute("SELECT name,data,mapping FROM jobs WHERE id=?", (job,)).fetchone()
        if not r:
            raise ValueError("Unknown job.")
        results = {i: json.loads(raw)["translation"] for i, raw in
                   c.execute("SELECT idx,result FROM entries WHERE job=? AND result IS NOT NULL", (job,))}
    doc = parse(r[0], r[1])
    mapping = Mapping.model_validate_json(r[2])
    doc.primary = mapping.primary.field
    return Response(doc.render(mapping.output, results, mapping.settings.code), media_type="application/octet-stream",
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''" + mapping.settings.code + "-" + quote(r[0])})


if Path("dist").exists():
    app.mount("/", StaticFiles(directory="dist", html=True), name="client")
