"""Model inventory and local operations for the bundled llama.cpp server."""
import json
import logging
import threading
import time
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import catalog, hub, benchmark as sampleset
from .hybrid import judge, selection_record
from .engine import gpu
from .providers import provider, reset_warm_model
from .schema import Settings
from .store import db

api=APIRouter(prefix="/api/manager")
lock=threading.Lock()
cancel=threading.Event()
task={"state":"idle"}


class Model(BaseModel):
    file: str


class Allocation(Model):
    gpu: int=Field(ge=-1,le=999)
    experts: int=Field(ge=0,le=256)
    context: int=Field(ge=512,le=131072)


class Removal(Model):
    confirm: str
    size: int


class Download(BaseModel):
    repo: str
    path: str
    sha: str


class Benchmark(Model):
    archive: bool=False
    scope: Literal["quick","full"]="quick"
    mode: Literal["judge","translation"]="translation"


def lookup(file):
    for model in catalog.inventory()["models"]:
        if model["file"]==file:
            return model
    raise ValueError("Model not found. Rescan the local folder.")


def active_batch():
    with db() as c:
        return bool(c.execute("SELECT 1 FROM jobs WHERE state IN ('Running','Stopping')").fetchone())


@contextmanager
def idle_router():
    if not catalog.router.managed:
        raise ValueError("Start Fjala with its built-in llama.cpp server.")
    if task.get("kind")=="benchmark" and task["state"]=="running":
        raise ValueError("Wait until the subtitle test finishes.")
    if active_batch() or not gpu.acquire(blocking=False):
        raise ValueError("Wait for active translations or reviews to finish before changing the server.")
    try:
        yield
    finally:
        gpu.release()


def reload_router(exclude=None):
    reset_warm_model()
    catalog.router.reload(exclude)


def progress(**changes):
    global task
    task={**task,**changes}


def background(kind,name,total,work):
    global task
    if not lock.acquire(blocking=False):
        raise ValueError("Another model operation is running.")
    cancel.clear()
    task=dict(kind=kind,name=name,state="running",done=0,total=total)

    def run():
        try:
            committed=work()
            progress(state="cancelled" if cancel.is_set() and not committed else "finished")
        except Exception as exc:
            logging.exception("Model operation failed")
            progress(state="failed",error=str(exc)[:240] if isinstance(exc,(ValueError,OSError))
                     else "Operation failed. Check data/app.log.")
        finally:
            lock.release()
    threading.Thread(target=run,daemon=True).start()
    return task


@api.get("")
def listing():
    return dict(**catalog.inventory(),archive=sampleset.has_archive(),managed=catalog.router.managed,active=catalog.router.active,
                error=catalog.router.error,batch=active_batch(),task=task)


@api.get("/task")
def operation():
    return task


@api.post("/rescan")
def rescan():
    with idle_router():
        reload_router()


@api.get("/files")
def find(repo:str):
    return hub.files(repo)


@api.post("/install")
def install(request:Download):
    def work():
        if hub.install(request.repo,request.path,request.sha,progress,cancel):
            progress(message="Verified. Updating the local model list…")
            try:
                with idle_router():
                    reload_router()
                progress(message="Installed and ready to use.")
            except ValueError:
                progress(message="Installed. Rescan when the model server is idle.")
            return True
    return background("install",request.path,0,work)


@api.post("/cancel")
def stop():
    cancel.set()


@api.post("/default")
def default(request:Model):
    with idle_router():
        model=lookup(request.file)
        if model["name"] not in catalog.router.active:
            raise ValueError("Rescan before selecting this judge.")
        catalog.save({**catalog.preferences(),"default":model["name"]})
    return model


@api.post("/configure")
def configure(request:Allocation):
    with idle_router():
        lookup(request.file)
        prefs=catalog.preferences()
        models={**prefs.get("models",{}),request.file:request.model_dump(exclude={"file"})}
        catalog.save({**prefs,"models":models})
        try:
            reload_router()
        except Exception:
            catalog.save(prefs)
            reload_router()
            raise


@api.post("/remove")
def remove(request:Removal):
    with idle_router():
        model=lookup(request.file)
        if request.confirm!=request.file or request.size!=model["size"]:
            raise ValueError("Check the exact filename and size before removing this model.")
        if model["name"]==catalog.inventory()["default"]:
            raise ValueError("Choose another default judge before removing this model.")
        with db() as c:
            for row in c.execute("SELECT mapping FROM jobs WHERE state='Paused'"):
                s=json.loads(row[0])["settings"]
                required=[s["model"]]
                if s["mode"] in ("Balanced","High quality"):
                    required.append(s.get("verifier"))
                if s["provider"]=="llama.cpp" and model["name"] in required:
                    raise ValueError("A paused job still uses this model. Finish that job first.")
        path=catalog.RUNTIME/request.file
        try:
            reload_router(exclude=request.file)
            if not catalog.gguf(path) or path.stat().st_size!=request.size:
                raise ValueError("File changed during removal.")
            path.unlink()
        except Exception:
            reload_router()
            raise
        prefs=catalog.preferences()
        prefs.get("models",{}).pop(request.file,None)
        catalog.save(prefs)


def test_choices(settings,entries,start,end):
    """Replay the saved options through the production judge, entirely offline."""
    records={}
    neighbors={}
    for i in range(start,end+1):
        before=entries[i-1]["source"] if i>start else ""
        after=entries[i+1]["source"] if i<end else ""
        key=str(i-start+1)
        records[key]=selection_record(entries[i]["result"]["candidates"],after)
        neighbors[key]=(before,after)
    answers=judge(settings,records,neighbors)
    samples=[]
    for i in range(start,end+1):
        original=entries[i]["result"]
        answer=answers[str(i-start+1)]
        choice=original["candidates"][int(answer.rstrip("!"))-1]
        samples.append(dict(id=str(i),source=entries[i]["source"],translation=choice["translation"],
                            language=choice["language"],flagged=answer.endswith("!"),
                            reference=original["translation"]))
    return samples


def test_translation(adapter,name,rows,archived):
    from .benchmark import scene, assemble
    prompt,schema,slots=scene(rows)
    with gpu:
        response=adapter.call(adapter.chat,dict(model=name,messages=[dict(role="user",content=prompt)],
            temperature=0,top_p=1,seed=42,max_tokens=1400,chat_template_kwargs={"enable_thinking":False},
            response_format=dict(type="json_schema",json_schema=dict(name="dialogue",strict=True,schema=schema))))
    try:
        answers=json.loads(response["choices"][0]["message"]["content"])
        translated=assemble(slots,answers)
        return [dict(id=row["id"],source=row["en"],translation=translated[row["id"]],
                     reference=archived.get(row["id"],"")) for row in rows]
    except (AssertionError,AttributeError,KeyError,IndexError,ValueError,TypeError) as exc:
        raise ValueError("The model did not preserve the required subtitle IDs or layout.") from exc


@api.post("/benchmark")
def benchmark(request:Benchmark):
    scenes=sampleset.scenes(request.scope,request.archive)
    model=lookup(request.file)
    name=model["name"]
    if not catalog.router.managed or name not in catalog.router.active:
        raise ValueError("Rescan before testing this model.")
    if active_batch():
        raise ValueError("Wait for the batch to finish before running a benchmark.")
    def work():
        progress(mode=request.mode,archive=request.archive)
        settings=Settings(provider="llama.cpp",url=catalog.URL+"/v1",model=name,temperature=0,
                          context=model["context"],top_p=1,tokens=1400)
        rows,entries,archived=sampleset.load(request.archive)
        adapter=provider(settings)
        samples=[]
        then=time.monotonic()
        for start,end,title in scenes:
            if cancel.is_set():
                break
            progress(message=title)
            if request.mode=="judge":
                batch=test_choices(settings,entries,start,end)
            else:
                batch=test_translation(adapter,name,rows[start-1:end],archived)
            samples=samples+batch
            progress(done=len(samples),samples=samples,seconds=round(time.monotonic()-then,1))
        if not cancel.is_set():
            suffix="" if request.archive else "-sample"
            catalog.write_file(catalog.DATA/f"benchmark-{name}-{request.mode}-{request.scope}{suffix}.json",
                               json.dumps(dict(model=name,mode=request.mode,samples=samples,
                                               seconds=task["seconds"]),ensure_ascii=False))
            progress(message="Compare meaning and grammar below. Timing includes model loading.")
    return background("benchmark",name,sum(b-a+1 for a,b,_ in scenes),work)
