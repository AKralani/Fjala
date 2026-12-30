"""Opt in to real model regression checks. No inference doubles in this file."""
import os
import re
import pytest
from backend.engine import translate
from backend.schema import Request, Source, Settings
from backend.store import setup

pytestmark = pytest.mark.skipif(os.getenv("FJALA_LIVE") != "1", reason="requires local model")


@pytest.mark.parametrize("en,it,es,expected,kind", [
    ("He bought 2 books yesterday.", "Lei ha comprato 3 libri ieri.", "Ella compró 3 libros ayer.",
     r"(?i)^(ai )?bleu (2|dy) libra", "conflicts"),
    ("The doctor will call you tomorrow.", "La dottoressa La chiamerà domani.", "La doctora le llamará mañana.",
     r"(?i)\b(mjekja|doktoresha)\b", "ambiguities"),
    ("They are happy.", "Sono felici.", "Ellas están felices.",
     r"(?i)\bato janë (të lumtura|të gëzuara)", None),
    ("I saw her duck.", "", "", r".+", "ambiguities"),
    ("Hello, {name}!\nWelcome to <b>our city</b>.", "", "",
     r"\{name\}.*\n.*<b>.+</b>", None),
])
def test_local_model(tmp_path, monkeypatch, en, it, es, expected, kind):
    monkeypatch.setenv("FJALA_DB", str(tmp_path/"live.db"))
    setup()
    req = Request(primary=Source(language="English", text=en),
                  secondary=[Source(language="Italian", text=it), Source(language="Spanish", text=es)],
                  settings=Settings(provider="llama.cpp", model="Hy-MT3-7B", mode="Balanced",
                                    temperature=0, url="http://127.0.0.1:8089/v1"))
    result = translate(req, record=False)
    print(result)
    assert re.search(expected, result["translation"])
    if kind:
        assert any(note["type"] == kind for note in result["review"])
