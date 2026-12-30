import json
import re
import threading
from .providers import provider, local_model
from .prompts import prompt
from .store import db, context, dump
from .verification import mask, restore, clean, checks, parse_review, agree

gpu = threading.Lock()


def translate(req, record=True):
    s = req.settings
    key, terms = context(req)
    notes = []
    text = req.primary.text
    masked, items = mask(text.strip(), terms)
    prefix = text[:len(text)-len(text.lstrip())]
    suffix = text[len(text.rstrip()):]
    with db() as c:
        hit = c.execute("SELECT translation FROM memory WHERE key=?", (key,)).fetchone()
    used = bool(hit and s.reuse and not req.regenerate)
    if s.mode == "Google GTX":
        from .hybrid import translate_group
        response = translate_group([req])[0]
        if record:
            with db() as c:
                c.execute("INSERT INTO history(data) VALUES (?)", (dump(dict(request=req.model_dump(), **response)),))
        return response
    if used:
        result = hit[0]
    elif not any(c.isalpha() for c in re.sub(r"<x\d+/>", "", masked)):
        result = text
    else:
        client = provider(s)
        verifier = s.verifier or s.model

        def run(stage, model, draft=""):
            if not local_model(model):
                raise ValueError("Choose an installed local model in Settings.")
            instruction = prompt(req, masked, terms, stage, model, draft, notes)
            if len(instruction) / 3 + s.tokens > s.context:
                raise ValueError("Estimated context exceeded. Split the text or increase context in Settings and on your server.")
            try:
                raw = client.generate(model, instruction, stage != "translate")
            except (KeyError, TypeError, IndexError) as e:
                raise ValueError("Unexpected provider response. Check the API type.") from e
            if not raw:
                raise ValueError("Empty model response.")
            return raw

        def review(stage, draft=""):
            raw = run(stage, verifier, draft)
            try:
                updated, extra = parse_review(raw)
                if draft:
                    updated = clean(updated,s.target)
                    restore(updated, items)
                notes.extend(extra)
                return updated
            except (ValueError, AttributeError, TypeError, IndexError):
                notes.append(dict(type="grammar", text="Could not validate this review pass. Check the draft manually."))
                return draft

        with gpu:
            if s.mode == "High quality":
                review("analyze")
            draft = clean(run("translate", s.model),s.target)
            if draft.startswith("{") and '"translation"' in draft:
                draft = clean(json.loads(draft)["translation"],s.target)
            if s.mode != "Fast":
                draft = review("verify", draft)
            final = agree(draft) if s.code=="sq" else draft
            if final != draft:
                notes.append(dict(type="grammar", text="Corrected plural adjective agreement with the explicit Albanian pronoun."))
            result = prefix + restore(final, items) + suffix
    notes.extend(checks(req, result, terms))
    response = dict(translation=result, review=list({n["text"]: n for n in notes}.values()), memory=used)
    if record:
        with db() as c:
            c.execute("INSERT INTO history(data) VALUES (?)", (dump(dict(request=req.model_dump(), **response)),))
    return response
