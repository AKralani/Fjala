from pathlib import Path

from backend.benchmark import load,scenes
from backend.files import Document
from backend.subtitles import times


def test_original_fixtures():
    rows, entries, refs = load(False)
    ids = [i for start,end,_ in scenes("full",False) for i in range(start,end+1)]
    assert list(entries)==ids
    for i in ids:
        options=[o["translation"] for o in entries[i]["result"]["candidates"]]
        assert len(set(options))==3 and refs[str(i)] in options
    timeline=None
    for lang in ("en","it","es"):
        path=Path("examples")/f"gate.{lang}.srt"
        doc=Document(path.name,path.read_bytes())
        assert [r["text"] for r in doc.rows]==[r[lang] for r in rows[:6]]
        timeline=timeline or times(doc)
        assert times(doc)==timeline
