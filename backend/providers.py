"""Loopback-only inference adapters. No redirects or environment proxies."""
import os
import re
import time
from contextvars import ContextVar
from urllib.parse import urlsplit

import httpx

from .schema import Connection, Settings


class ModelTimeout(ValueError):
    """Local inference timed out after connecting to the model server."""


# The bundled router loads one model at a time. A switch can involve a
# multi-gigabyte disk read before the first prompt is processed.
_last_inference = (None, 0.0)
batch_job = ContextVar("batch_job", default=None)
_waiting = {}


def inference_status(job):
    active = _waiting.get(job)
    if active:
        model, started, cold = active
        return dict(model=model, seconds=int(time.monotonic()-started), cold=cold)


def reset_warm_model():
    global _last_inference
    _last_inference = (None, 0.0)


def endpoint(config: Connection):
    u = urlsplit(config.url.strip())
    if (u.scheme not in ("http", "https") or u.hostname not in ("127.0.0.1", "localhost", "::1")
            or u.username is not None or u.query or u.fragment or "\\" in config.url):
        raise ValueError("Use a local URL with localhost, 127.0.0.1 or [::1].")
    host = "[::1]" if u.hostname == "::1" else "127.0.0.1"
    return f"{u.scheme}://{host}" + (f":{u.port}" if u.port else "") + u.path.rstrip("/")


def priority(model):
    key = re.sub(r"[^a-z0-9.]", "", model.lower())
    for i, name in enumerate(("hymt37b", "hymt31.8b", "indextranslate9b", "translategemma", "hymt330b")):
        if name in key:
            return i
    return 5


class Compatible:
    listing = "/models"
    chat = "/chat/completions"

    def __init__(self, config):
        self.config = config
        self.url = endpoint(config)

    def call(self, path, body=None):
        global _last_inference
        headers = {}
        if self.url == os.getenv("FJALA_KEY_URL") and os.getenv("FJALA_API_KEY"):
            headers["Authorization"] = "Bearer " + os.environ["FJALA_API_KEY"]
        model=(self.url,body["model"]) if body else None
        cold=body and self.config.provider=="llama.cpp" and (
            model!=_last_inference[0] or time.monotonic()-_last_inference[1]>600)
        seconds=900 if cold else 300 if body else 5
        job=batch_job.get() if body else None
        if job is not None:
            _waiting[job]=(body["model"],time.monotonic(),bool(cold))
        try:
            with httpx.Client(timeout=httpx.Timeout(seconds,connect=5), trust_env=False) as client:
                r = client.request("POST" if body else "GET", self.url + path, json=body, headers=headers)
                r.raise_for_status()
                data=r.json()
                if body:
                    _last_inference=(model,time.monotonic())
                return data
        except httpx.HTTPStatusError as e:
            if re.search(r"bad[_ ]alloc|out of memory|failed to allocate", e.response.text[:2000], re.I):
                raise ValueError("Local model ran out of memory. Free RAM or lower GPU layers or context in Models, then resume.") from e
            raise ValueError(f"Local server returned HTTP {e.response.status_code}. Check model, context and endpoint.") from e
        except httpx.ReadTimeout as e:
            if body:
                reset_warm_model()
                raise ModelTimeout(f"Local model {body['model']} did not respond within {seconds}s. "
                                   "Check available RAM and GPU memory, then resume.") from e
            raise ValueError("Timed out reading the local model list.") from e
        except httpx.HTTPError as e:
            raise ValueError("Cannot reach the local server. Start it or change the provider in Settings.") from e
        finally:
            if job is not None:
                _waiting.pop(job,None)

    def discover(self):
        return [m["id"] for m in self.call(self.listing)["data"]]

    def generate(self, model, prompt, structured):
        s: Settings = self.config
        body = dict(model=model, messages=[dict(role="user", content=prompt)],
                    temperature=s.temperature, top_p=s.top_p, max_tokens=s.tokens, stream=False)
        if s.provider == "llama.cpp":
            body["top_k"] = s.top_k
            if "qwen3.5" in model.lower():
                body["chat_template_kwargs"] = {"enable_thinking": False}
        if isinstance(structured, dict):
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "subtitle_review", "strict": True, "schema": structured}}
        elif structured:
            body["response_format"] = {"type": "json_object"}
        choice = self.call(self.chat, body)["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("Output truncated. Increase the token budget or shorten the text.")
        return choice["message"]["content"]


class Ollama(Compatible):
    listing = "/api/tags"
    chat = "/api/chat"

    def discover(self):
        return [m["name"] for m in self.call(self.listing)["models"]]

    def generate(self, model, prompt, structured):
        s = self.config
        body = dict(model=model, messages=[dict(role="user", content=prompt)], stream=False,
                    options=dict(num_ctx=s.context, num_predict=s.tokens, temperature=s.temperature,
                                 top_k=s.top_k, top_p=s.top_p))
        if structured:
            body["format"] = "json"
        result = self.call(self.chat, body)
        if result.get("done_reason") == "length":
            raise ValueError("Output truncated. Increase the token budget.")
        return result["message"]["content"]


def provider(config):
    return (Ollama if config.provider == "Ollama" else Compatible)(config)


def local_model(name):
    return bool(name.strip()) and not re.search(r"(?i)(?:[:_-]cloud\b|\.com/.*cloud)", name)
