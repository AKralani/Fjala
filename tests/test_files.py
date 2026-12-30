import io
import json
import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from lxml import etree

from backend.files import Document, aligned
from backend.schema import Mapping
from backend import jobs, store


def mapping():
    return Mapping(primary=dict(language="English", field="en", key="id"),
                   secondary=[dict(language="Italian", field="it", file=1, key="id")],
                   settings=dict(provider="Ollama", url="http://localhost:11434", model="a"))


def test_join_and_csv():
    d = Document("a.csv", b'id,en\r\n01,"Hello, dear"\r\n02,World\r\n03,Moon\r\n')
    refs = Document("b.csv", b"id,it\n02,Mondo\n01,Ciao")
    rows = list(aligned([d, refs], mapping()))
    assert [r[1]["secondary"] for r in rows] == [[dict(language="Italian", text=s, enabled=True)]
                                                  for s in ("Ciao", "Mondo")] + [[]]
    result = d.render("sq", {0:"Përshëndetje",1:"Botë"})
    assert '01,"Hello, dear",Përshëndetje\r\n02,World,Botë' in result.decode()


@pytest.mark.parametrize("raw", [b"id,it\n01,A\n01,B", b"id,it\n,B", b"id,it\n05,B"])
def test_reject_bad_join(raw):
    with pytest.raises(ValueError):
        list(aligned([Document("a.csv", b"id,en\n01,Hello"), Document("b.csv", raw)], mapping()))


def test_json():
    d = Document("a.json", b'{"meta":2,"entries":[{"id":1,"en":"Hi","it":"Ciao"}]}')
    assert json.loads(d.render("sq",{0:"Çkemi"})) == dict(meta=2,entries=[dict(id=1,en="Hi",it="Ciao",sq="Çkemi")])
    d = Document("b.json", b'{"id":"A","actions":{"ok":"Yes"}}')
    assert json.loads(d.render("sq",{0:"Po"})) == {"id":"A","actions":{"ok":"Po"}}


def test_txt_srt():
    doc = Document("test.txt", b"\xef\xbb\xbfHi\r\n\r\nHello\n")
    assert doc.render("", {0:"Çkemi"}) == "\ufeffÇkemi\r\n\r\nHello\n".encode()
    raw = b"9\r\n00:01:05,300 --> 00:01:06,600\r\nHi\r\nthere\r\n\r\n20\r\n00:01:06,601 --> 00:01:07,111\r\nBye\r\n"
    sub = Document("a.srt", raw)
    assert sub.rows == [dict(id="9",text="Hi\r\nthere"),dict(id="20",text="Bye")]
    assert sub.render("", {1:"Mirupafshim"}) == raw.replace(b"Bye", b"Mirupafshim")


def test_workbook():
    book = Workbook()
    book.active.append(["id","en","calc"])
    book.active.append([7,"Hello","=A2+1"])
    book.active["B2"].font = Font(bold=True)
    book.create_sheet("Untouched")["A1"] = 42
    buf = io.BytesIO()
    book.save(buf)
    d = Document("test.xlsx", buf.getvalue())
    d.primary = "en"
    out = load_workbook(io.BytesIO(d.render("sq", {0:"Përshëndetje"})))
    assert out.active["D2"].value == "Përshëndetje" and out.active["D2"].font.bold
    assert out.active["C2"].value == "=A2+1" and out["Untouched"]["A1"].value == 42


def test_xliff_inline():
    d = Document("a.xlf", b'<xliff xmlns="urn:test" version="1.2"><file><body><trans-unit id="a"><source>Hello <g id="7">world</g>!</source></trans-unit><trans-unit translate="no" id="b"><source>Hidden</source></trans-unit></body></file></xliff>')
    assert len(d.rows) == 1
    converted = d.rows[0]["text"].replace("Hello","Tung").replace("world","botë")
    xml = etree.fromstring(d.render("",{0:converted}))
    assert xml.find(".//{*}source/{*}g").text == "world"
    assert xml.find(".//{*}target/{*}g").text == "botë"
    assert xml.find(".//{*}target/{*}g").get("id") == "7"


def test_job_retry_pause_and_restart(tmp_path,monkeypatch):
    monkeypatch.setenv("FJALA_DB", str(tmp_path/"jobs.db"))
    store.setup()
    raw = b"id,en\n1,one\n2,two\n3,three"
    config = mapping()
    config.secondary = []
    job = jobs.create([Document("a.csv", raw)], raw, config)
    calls = []
    def translate(req,record):
        calls.append(req.primary.text)
        if len(calls) == 1:
            jobs.control(job, "cancel")
        if len(calls) == 2:
            raise ValueError("retry")
        return {"translation":"ok"}
    monkeypatch.setattr(jobs,"translate",translate)
    monkeypatch.setattr(jobs.workers,"submit",lambda f,j:f(j))
    jobs.control(job,"resume")
    assert calls == ["one"]
    with store.db() as db:
        assert db.execute("SELECT state FROM jobs").fetchone()[0] == "Paused"
        db.execute("UPDATE jobs SET state='Running'")
    store.setup()
    jobs.control(job,"resume")
    jobs.control(job,"retry",config.settings)
    assert calls == ["one","two","three","two"]
    with store.db() as db:
        assert db.execute("SELECT count(result) FROM entries").fetchone()[0] == 3
