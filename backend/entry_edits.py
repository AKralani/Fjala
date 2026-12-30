"""Save final batch wording without changing model decisions or candidate text."""
import json
import re

from pydantic import BaseModel

from .schema import Mapping, Request
from .store import db, dump, context
from .subtitle_review import layout
from .verification import checks, mask


class Edit(BaseModel):
    index: int
    expected: str
    text: str | None = None  # null restores the version before manual editing


def checked_text(original, text, terms, subtitle):
    if not text.strip() or "\x00" in text:
        raise ValueError("Enter a nonempty translation.")
    # Browser textareas normalize line endings. Keep the file's exact separators.
    separators = re.findall(r"\r\n|\r|\n", original)
    lines = re.split(r"\r\n|\r|\n", text)
    if len(lines) != len(separators)+1:
        raise ValueError("Keep the same number of lines.")
    text = lines[0] + "".join(s+t for s,t in zip(separators,lines[1:]))
    if mask(original,terms)[1] != mask(text,terms)[1]:
        raise ValueError("Keep protected terms, tags, line spacing and placeholders unchanged.")
    if subtitle:
        for old,new in zip(layout(original),layout(text),strict=True):
            if (old[0],old[2]) != (new[0],new[2]) or not new[1].strip():
                raise ValueError("Keep speaker dashes, styles and every subtitle line.")
    return text


def save(job, edits, choice=None):
    """Validate every edit before committing the transaction. Reject stale drafts."""
    if not edits or len({e.index for e in edits})!=len(edits):
        raise ValueError("Choose distinct entries to save.")
    saved = {}
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT mapping,name FROM jobs WHERE id=?",(job,)).fetchone()
        if not row:
            raise ValueError("Job unavailable.")
        settings=Mapping.model_validate_json(row[0]).settings
        subtitle=row[1].lower().endswith(".srt")
        for edit in edits:
            row=c.execute("SELECT result,input FROM entries WHERE job=? AND idx=? AND result IS NOT NULL",
                          (job,edit.index)).fetchone()
            if not row:
                raise ValueError("Entry unavailable.")
            result=json.loads(row[0])
            previous=result["translation"]
            data=json.loads(row[1])
            cue=data.get("cue") or edit.index+1
            if choice is None and result["translation"]!=edit.expected:
                raise ValueError(f"Entry {cue} changed elsewhere. Reopen the job before saving.")
            req=Request(settings=settings,**data)
            _,terms=context(req)
            if choice is not None:
                options=result.get("candidates",[])
                if not 0<=choice<len(options) or not options[choice]["eligible"]:
                    raise ValueError("Choose a candidate with matching formatting.")
                text=options[choice]["translation"]
                if choice==result["selected"]:
                    result.pop("override",None)
                else:
                    result["override"]=choice
                result.pop("beforeEdit",None)
                result.update(translation=text,review=checks(req,text,terms))
            else:
                original=result.get("beforeEdit",{}).get("translation",result["translation"])
                try:
                    text=original if edit.text is None else checked_text(original,edit.text,terms,subtitle)
                except ValueError as exc:
                    raise ValueError(f"Entry {cue} · {exc}") from exc
                if text==original:
                    result.update(result.pop("beforeEdit",{}))
                else:
                    result.setdefault("beforeEdit",dict(translation=original,review=result["review"]))
                    result.update(translation=text,review=checks(req,text,terms))
            if result["translation"]!=previous:
                result.pop("reviewed",None)
                result.pop("diagnosis",None)
            c.execute("UPDATE entries SET result=? WHERE job=? AND idx=?",(dump(result),job,edit.index))
            saved[edit.index]=result
    return saved
