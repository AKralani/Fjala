"""Paired experiment with frozen drafts, isolated from reference edits and application data."""
import csv
import json
import os
from pathlib import Path

import pytest

from backend.prompts import prompt
from backend.providers import provider
from backend.schema import Request, Settings, Source
from backend.verification import mask, clean, parse_review, restore

pytestmark = pytest.mark.skipif(os.getenv("FJALA_COMPARE") != "1", reason="optional episode benchmark")


def test_compare_episode_verifiers():
    folder = Path("subtitles/Fjala")
    drafts = json.loads((folder / "fast.json").read_text(encoding="utf8"))
    with (folder / "alignment.csv").open(encoding="utf-8-sig",newline="") as source:
        refs = list(csv.DictReader(source))
    paired = {}
    for model in ("Hy-MT3-7B", "Qwen3.5-9B"):
        paired[model] = {}
        settings = Settings(provider="llama.cpp",url="http://127.0.0.1:8089/v1",
                            model="Hy-MT3-7B",verifier=model,temperature=0,tokens=384)
        client = provider(settings)
        for n in [2,3,6,12,62,69,84,156,199,216,220,340,388,428,513]:
            r = refs[n-1]
            original = drafts[n-1]
            assert original["source"] == r["en"]
            if not original["result"]:
                continue
            req = Request(primary=Source(language="English",text=r["en"]),
                          secondary=[Source(language=lang,text=r[field]) for field,lang in
                                     [("it","Italian"),("es","Spanish")] if r[field]], settings=settings)
            source, items = mask(r["en"],[])
            draft, protected = mask(original["result"]["translation"],[])
            assert items == protected
            instruction = prompt(req,source,[],"verify",model,draft)
            try:
                raw = client.generate(model,instruction,True)
                corrected, notes = parse_review(raw)
                result = dict(translation=restore(clean(corrected),items),notes=notes)
            except (ValueError,TypeError,AttributeError,IndexError) as exc:
                result = dict(error=str(exc)[:150])
            paired[model][n] = result
            (folder/"Qwen"/"paired.json").write_text(json.dumps(paired,ensure_ascii=False,indent=2),encoding="utf8")
    assert paired["Hy-MT3-7B"].keys()==paired["Qwen3.5-9B"].keys()
    assert len(paired["Qwen3.5-9B"])==11
    assert all(any("translation" in item for item in run.values()) for run in paired.values())
