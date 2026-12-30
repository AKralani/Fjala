import hashlib
import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import catalog, hub, model_manager as manager
from backend.main import app
from backend.store import db


WEIGHT=b"GGUF"+(3).to_bytes(4,"little")+(1).to_bytes(8,"little")+bytes(32)
GEMMA="gemma-4-26B-A4B-it-UD-IQ4_XS.gguf"


@pytest.fixture
def client(tmp_path,monkeypatch):
    runtime=tmp_path/"weights"
    runtime.mkdir()
    monkeypatch.setattr(catalog,"RUNTIME",runtime)
    monkeypatch.setattr(catalog,"DATA",tmp_path)
    monkeypatch.setattr(catalog,"PREFS",tmp_path/"prefs.json")
    monkeypatch.setattr(catalog,"PRESET",tmp_path/"router.ini")
    monkeypatch.setenv("FJALA_DB",str(tmp_path/"test.sqlite3"))
    monkeypatch.setattr(manager,"task",{"state":"idle"})
    monkeypatch.setattr(manager,"cancel",threading.Event())
    router=catalog.Router()
    router.managed=True
    monkeypatch.setattr(catalog,"router",router)
    def reload(exclude=None):
        router.active=tuple(m["name"] for m in catalog.inventory()["models"] if m["file"]!=exclude)
    monkeypatch.setattr(router,"reload",reload)
    with TestClient(app,base_url="http://testserver/api/manager/") as c:
        yield c


def test_empty_then_gemma_only(client):
    assert client.get("http://testserver/api/manager").json()["models"]==[]
    folder=catalog.RUNTIME
    for name in [GEMMA,"mmproj-vision.gguf","x-00001-of-00002.gguf","x.part"]:
        (folder/name).write_bytes(WEIGHT)
    (folder/"bad.gguf").write_bytes(b"not a model")
    client.post("rescan").raise_for_status()
    result=client.get("http://testserver/api/manager").json()
    assert result["default"]==catalog.PREFERRED
    assert result["active"]==[catalog.PREFERRED]
    assert result["total"]==len(WEIGHT) and len(result["ignored"])==3
    preset=catalog.render(result["models"])
    assert "Hy-MT" not in preset and "Qwen" not in preset
    for value in ["n-cpu-moe = 25","cache-ram = 0","ubatch-size = 256"]:
        assert value in preset


def test_configure_default_and_removal(client):
    for name in (GEMMA,"extra.gguf"):
        (catalog.RUNTIME/name).write_bytes(WEIGHT)
    body=dict(file="extra.gguf")
    assert client.post("default",json=body).status_code==400
    client.post("rescan").raise_for_status()
    opts=dict(gpu=-1,context=8192,experts=4)
    client.post("configure",json={**body,**opts}).raise_for_status()
    assert manager.lookup("extra.gguf").items()>=opts.items()
    assert client.post("configure",json={**body,**opts,"gpu":-2}).status_code==422
    client.post("default",json=body).raise_for_status()
    assert client.get("http://testserver/api/manager").json()["default"]=="extra"
    payload={**body,"confirm":"extra.gguf","size":len(WEIGHT)}
    assert client.post("remove",json=payload).status_code==400
    client.post("default",json=dict(file=GEMMA)).raise_for_status()
    for invalid in [dict(confirm=""),dict(file="../extra.gguf"),dict(size=1)]:
        assert client.post("remove",json={**payload,**invalid}).status_code==400
    assert (catalog.RUNTIME/"extra.gguf").read_bytes()==WEIGHT
    client.post("remove",json=payload).raise_for_status()
    assert not (catalog.RUNTIME/"extra.gguf").exists()
    assert (catalog.RUNTIME/GEMMA).read_bytes()==WEIGHT
    assert client.get("http://testserver/api/manager").json()["active"]==[catalog.PREFERRED]
    assert "extra.gguf" not in catalog.preferences()["models"]


def test_protect_jobs(client):
    for name in (GEMMA,"extra.gguf"):
        (catalog.RUNTIME/name).write_bytes(WEIGHT)
    with db() as c:
        c.execute("INSERT INTO jobs(state,mapping) VALUES ('Running',?)",
                  (json.dumps({"settings":{"model":"extra","provider":"llama.cpp","mode":"Google GTX"}}),))
    assert client.post("rescan").status_code==400
    with db() as c:
        c.execute("UPDATE jobs SET state='Paused'")
    payload=dict(file="extra.gguf",confirm="extra.gguf",size=len(WEIGHT))
    assert "paused" in client.post("remove",json=payload).json()["detail"]
    assert (catalog.RUNTIME/"extra.gguf").is_file()


def test_bad_settings_roll_back(client,monkeypatch):
    (catalog.RUNTIME/GEMMA).write_bytes(WEIGHT)
    def reload(exclude=None):
        if manager.lookup(GEMMA)["context"]==8192:
            raise ValueError("Invalid configuration")
    monkeypatch.setattr(catalog.router,"reload",reload)
    assert client.post("configure",json=dict(file=GEMMA,context=8192,gpu=99,experts=25)).status_code==400
    assert manager.lookup(GEMMA)["context"]==4096


@pytest.mark.parametrize("case",["ok","cancel","invalid","redirect","duplicate"])
def test_public_download(client,monkeypatch,case):
    sha=hashlib.sha256(WEIGHT).hexdigest()
    path="folder/extra.gguf"
    dest=catalog.RUNTIME/"extra.gguf"
    def reply(request):
        if request.url.path.startswith("/api/"):
            return httpx.Response(200,json=dict(sha="a"*40,siblings=[
                dict(rfilename=path,lfs=dict(size=len(WEIGHT),sha256=sha)),
                dict(rfilename="../other.gguf",lfs=dict(size=len(WEIGHT),sha256=sha))]))
        assert "/resolve/"+"a"*40+"/" in request.url.path
        if case=="redirect":
            return httpx.Response(302,headers={"location":"http://localhost/other"})
        return httpx.Response(200,content=WEIGHT[::-1] if case=="invalid" else WEIGHT)
    original=httpx.Client
    monkeypatch.setattr(httpx,"Client",lambda **kw:original(transport=httpx.MockTransport(reply),**kw))
    assert len(hub.files("org/repo"))==1
    cancel=threading.Event()
    if case=="cancel":
        cancel.set()
    if case=="duplicate":
        dest.write_bytes(b"keep")
    def download():
        hub.install("org/repo",path,sha,lambda **kwargs:None,cancel)
    if case in ["redirect","invalid","duplicate"]:
        with pytest.raises(ValueError):
            download()
    else:
        download()
    if case=="duplicate":
        assert dest.read_bytes()==b"keep"
    elif case=="ok":
        assert dest.read_bytes()==WEIGHT
    else:
        assert not dest.exists()
    assert not list(catalog.RUNTIME.glob("*.part"))


@pytest.mark.skipif(not (catalog.ROOT/"subtitles/Fjala/Albanian/26B-A4B.json").exists(),
                    reason="optional local episode archive")
@pytest.mark.parametrize(("scope","count"),[("quick",13),("full",134)])
def test_local_scene_comparison(client,monkeypatch,scope,count):
    (catalog.RUNTIME/GEMMA).write_bytes(WEIGHT)
    client.post("rescan").raise_for_status()
    class Local:
        chat="local"
        def call(self,path,body):
            ids=body["response_format"]["json_schema"]["schema"]["required"]
            answers=json.dumps(dict.fromkeys(ids,"Mjaft fjalë për dy rreshta"))
            return dict(choices=[dict(message=dict(content=answers))])
    monkeypatch.setattr(manager,"provider",lambda config:Local())
    client.post("benchmark",json=dict(file=GEMMA,archive=True,scope=scope)).raise_for_status()
    assert manager.lock.acquire(timeout=5)
    manager.lock.release()
    result=client.get("http://testserver/api/manager").json()["task"]
    assert result["state"]=="finished",result.get("error")
    assert result["done"]==result["total"]==len(result["samples"])==count
    assert all(row["translation"] and row["reference"] for row in result["samples"])


@pytest.mark.skipif(not (catalog.ROOT/"subtitles/Fjala/GTX/entries.json").exists(),
                    reason="optional local GTX archive")
def test_replay_saved_gtx_choices(client,monkeypatch):
    from backend.providers import Compatible
    from backend import gtx
    (catalog.RUNTIME/GEMMA).write_bytes(WEIGHT)
    client.post("rescan").raise_for_status()
    monkeypatch.setattr(gtx,"_fetch",lambda *a:pytest.fail("replay must never contact Google"))
    def choose(self,model,prompt,schema):
        assert model==catalog.PREFERRED
        return json.dumps({key:value["enum"][1] for key,value in schema["properties"].items()})
    monkeypatch.setattr(Compatible,"generate",choose)
    client.post("benchmark",json=dict(file=GEMMA,archive=True,scope="full",mode="judge")).raise_for_status()
    assert manager.lock.acquire(timeout=5)
    manager.lock.release()
    result=client.get("task").json()
    assert result["state"]=="finished",result.get("error")
    assert result["done"]==134
    assert all(row["translation"] and row["flagged"] and row["language"] for row in result["samples"])



@pytest.mark.parametrize("mode",["judge","translation"])
def test_bundled_dialogue_without_private_archive(client,monkeypatch,mode):
    from backend import benchmark
    from backend.providers import Compatible
    monkeypatch.setattr(benchmark,"ARCHIVE",catalog.DATA/"missing")
    (catalog.RUNTIME/GEMMA).write_bytes(WEIGHT)
    client.post("rescan").raise_for_status()
    def generate(self,model,instruction,schema):
        return json.dumps({k:"1" for k in schema["required"]})
    def call(self,path,body):
        schema=body["response_format"]["json_schema"]["schema"]
        return {"choices":[{"message":{"content":json.dumps({k:"Mirëdita!" for k in schema["required"]})}}]}
    monkeypatch.setattr(Compatible,"generate",generate)
    monkeypatch.setattr(Compatible,"call",call)
    client.post("benchmark",json=dict(file=GEMMA,scope="full",mode=mode)).raise_for_status()
    assert manager.lock.acquire(timeout=5)
    manager.lock.release()
    result=client.get("task").json()
    assert result["state"]=="finished",result.get("error")
    assert result["done"]==18 and all(s["reference"] for s in result["samples"])
    assert client.post("benchmark",json=dict(file=GEMMA,archive=True)).status_code==400
