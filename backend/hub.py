"""Explicit public-repository downloads only. Never execute repository code."""
import hashlib
import os
from pathlib import PurePosixPath
import re
import secrets
import shutil
from urllib.parse import quote

import httpx

from . import catalog


def files(repo):
    if not re.fullmatch(r"[\w-][\w.-]{0,95}/[\w-][\w.-]{0,95}",repo,re.ASCII) or ".." in repo:
        raise ValueError("Enter a Hugging Face repository as owner/model.")
    try:
        with httpx.Client(timeout=25,trust_env=False,follow_redirects=True,max_redirects=4,
                          event_hooks={"request":[trusted]}) as client:
            result=client.get(f"https://huggingface.co/api/models/{repo}",params={"blobs":"true"})
            result.raise_for_status()
            info=result.json()
    except (httpx.HTTPError,ValueError) as exc:
        raise ValueError("Cannot read this public repository. Check the ID and your connection.") from exc
    revision=info.get("sha","")
    if not re.fullmatch("[0-9a-f]{40}",revision):
        raise ValueError("Missing repository revision.")
    items=[]
    for row in info.get("siblings",[]):
        path=row["rfilename"]
        name=PurePosixPath(path).name
        meta=row.get("lfs") or {}
        if (catalog.valid_name(name) and not path.startswith("/") and "\\" not in path
                and ".." not in path.split("/") and meta.get("size",0)>24
                and re.fullmatch("[0-9a-f]{64}",meta.get("sha256",""))):
            items.append(dict(path=path,file=name,size=meta["size"],sha=meta["sha256"],revision=revision))
    if not items:
        raise ValueError("No single-file GGUF weights with published checksums in this repository.")
    return sorted(items,key=lambda m:m["size"])


def trusted(request):
    host=request.url.host.lower()
    if request.url.scheme!="https" or request.url.port not in (None,443) or not (
            host=="huggingface.co" or host.endswith((".huggingface.co",".hf.co"))):
        raise ValueError("Download left Hugging Face. Stopped before following the redirect.")


def install(repo,path,sha,progress,cancel):
    item=next((m for m in files(repo) if m["path"]==path and m["sha"]==sha),None)
    if not item:
        raise ValueError("File changed. Look up the repository again.")
    if cancel.is_set():
        return
    catalog.RUNTIME.mkdir(exist_ok=True)
    target=catalog.RUNTIME/item["file"]
    if target.exists() or target.is_symlink():
        raise ValueError("This filename already exists in the local models folder.")
    size=item["size"]
    if shutil.disk_usage(catalog.RUNTIME).free<size+256*1024**2:
        raise ValueError("Insufficient free disk space. Keep at least 256 MiB free after installation.")
    url=f"https://huggingface.co/{repo}/resolve/{item['revision']}/{quote(path,safe='/')}"
    tmp=catalog.RUNTIME/("."+secrets.token_hex(12)+".part")
    digest=hashlib.sha256()
    done=0
    try:
        with httpx.Client(timeout=60,trust_env=False,follow_redirects=True,max_redirects=6,
                          event_hooks={"request":[trusted]}) as client:
            with client.stream("GET",url) as response:
                response.raise_for_status()
                with tmp.open("xb") as output:
                    for block in response.iter_bytes(1024*1024):
                        if cancel.is_set():
                            return
                        done+=len(block)
                        if done>size:
                            raise ValueError("Received a larger file than expected.")
                        digest.update(block)
                        output.write(block)
                        progress(done=done,total=size)
        if done!=size or digest.hexdigest()!=sha or not catalog.gguf(tmp):
            raise ValueError("Download did not match the published size, checksum or GGUF header.")
        if not cancel.is_set():
            # Publish atomically without replacing a file added mid-download.
            if os.name=="nt":
                tmp.rename(target)
            else:
                target.hardlink_to(tmp)
            return True
    except httpx.HTTPError as exc:
        raise ValueError("Download failed. Check your connection and that the weights are public.") from exc
    finally:
        tmp.unlink(missing_ok=True)
