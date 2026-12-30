"""Discover standalone GGUF weights and build a local-only llama.cpp preset."""
import configparser
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".runtime"
DATA = ROOT / "data"
PREFS = DATA / "model-settings.json"
PRESET = DATA / "router.ini"
URL = "http://127.0.0.1:8089"
PREFERRED = "Gemma-4-26B-A4B"


def valid_name(name):
    return (bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_. -]{0,180}\.gguf",name,re.I))
            and not (hasattr(os.path,"isreserved") and os.path.isreserved(name))
            and not re.search(r"mmproj|(?:^|-)projector-|-\d{5}-of-\d{5}",name,re.I))


def gguf(path):
    try:
        if not path.is_file() or path.is_symlink() or path.resolve().parent!=RUNTIME.resolve():
            return False
        with path.open("rb") as f:
            header=f.read(24)
        return (len(header)==24 and header[:4]==b"GGUF" and
                int.from_bytes(header[4:8],"little") in (2,3) and
                int.from_bytes(header[8:16],"little")>0)
    except OSError:
        return False


def preferences():
    return json.loads(PREFS.read_text("utf8")) if PREFS.exists() else {}


def write_file(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix("."+secrets.token_hex(6)+".tmp")
    try:
        with tmp.open("x",encoding="utf8") as f:
            f.write(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def save(prefs):
    write_file(PREFS,json.dumps(prefs,indent=2))


def inventory():
    base=configparser.ConfigParser(interpolation=None)
    base.read_string("[metadata]\n"+(ROOT/"models.ini").read_text("utf8"))
    known={Path(base[s]["model"]).name.casefold():s for s in base.sections() if "model" in base[s]}
    prefs=preferences()
    models=[]
    aliases={name.casefold() for name in known.values()}
    ignored=[]
    for file in sorted(RUNTIME.glob("*.gguf")):
        if not valid_name(file.name) or not gguf(file):
            ignored.append(file.name)
            continue
        alias=known.get(file.name.casefold())
        defaults=base[alias] if alias else {}
        if not alias:
            alias=file.stem.replace(" ","-")
            while alias.casefold() in aliases:
                alias+="-local"
            aliases.add(alias.casefold())
        custom=prefs.get("models",{}).get(file.name,{})
        layers=defaults.get("n-gpu-layers","auto")
        models.append(dict(name=alias,file=file.name,size=file.stat().st_size,
            gpu=custom.get("gpu",-1 if layers=="auto" else int(layers)),
            experts=custom.get("experts",int(defaults.get("n-cpu-moe",0))),
            context=custom.get("context",int(defaults.get("ctx-size",4096))),
            reasoning=defaults.get("reasoning")))
    names=[m["name"] for m in models]
    default=next((n for n in (prefs.get("default"),PREFERRED,*names) if n in names),"")
    return dict(models=models,ignored=ignored,default=default,
                total=sum(m["size"] for m in models),free=shutil.disk_usage(RUNTIME if RUNTIME.exists() else ROOT).free,
                folder=str(RUNTIME))


def render(models):
    lines=["version = 1"]
    for m in models:
        lines+=["",f"[{m['name']}]",f"model = .runtime/{m['file']}",
                f"ctx-size = {int(m['context'])}",
                "n-gpu-layers = "+("auto" if m["gpu"]==-1 else str(int(m["gpu"])))]
        if m["experts"]:
            lines.append(f"n-cpu-moe = {int(m['experts'])}")
        if m["reasoning"]:
            lines.append("reasoning = "+m["reasoning"])
        lines+=["cache-ram = 0","ubatch-size = 256"]
    return "\n".join(lines)+"\n"


class Router:
    """Manage only a server started by this Fjala process."""
    managed=False
    process=None
    active=()
    error=""

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=20)
        self.process=None
        self.active=()

    def reload(self,exclude=None):
        if not self.managed:
            raise ValueError("Start Fjala with its built-in llama.cpp server to apply model changes.")
        models=[m for m in inventory()["models"] if m["file"]!=exclude]
        self.stop()
        self.error=""
        if not models:
            return
        write_file(PRESET,render(models))
        with (DATA/"model.log").open("w",encoding="utf8") as log:
            self.process=subprocess.Popen([str(RUNTIME/"llama-server.exe"),
                "--models-preset",str(PRESET),"--models-max","1","-np","1",
                "--host","127.0.0.1","--port","8089","--no-ui"],
                cwd=ROOT,stdout=log,stderr=log,
                env={**os.environ,"LLAMA_API_KEY":os.environ["FJALA_API_KEY"]})
        with httpx.Client(timeout=2,trust_env=False) as client:
            for _ in range(120):
                if self.process.poll() is not None:
                    break
                try:
                    if client.get(URL+"/health").is_success:
                        self.active=tuple(m["name"] for m in models)
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(.25)
        self.stop()
        self.error="Model server failed to start. Check data/model.log and rescan."
        raise ValueError(self.error)


router=Router()
