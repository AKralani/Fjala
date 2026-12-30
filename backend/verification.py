import json
import re
from .prompts import pronoun_hint

PROTECTED = re.compile(
    r"<!--[\s\S]*?-->|<(?:script|style)\b[^>]*>[\s\S]*?</(?:script|style)>|"
    r"""</?[A-Za-z_](?:[^<>"']|"[^"]*"|'[^']*')*>|"""
    r"&(?:#\d+|#x[\da-f]+|\w+);|\$\{[^{}\n]*\}|\{\{[^{}\n]*\}\}|\{[^{}\n]*\}|"
    r"\[\[[^]\n]+\]\]|%(?:\d+\$|\(\w+\))?[-+0-9.]*[sdifux@]|%\d+|%\w+%|"
    r"\\[nrt]|[ \t]*(?:\r\n|\n|\r)[ \t]*|\t+|https?://[^\s<>]+|[\w.+-]+@[\w.-]+\.\w+|"
    r"⟦\d+⟧", re.I)


def mask(text, terms):
    names = [re.escape(t["source"]) for t in terms if t["kind"] in ("Name", "Keep unchanged")]
    pat = PROTECTED
    if names:
        pat = re.compile(pat.pattern + r"|(?<!\w)(?:" + "|".join(sorted(names, key=len, reverse=True)) + r")(?!\w)", re.I)
    items = []

    def replace(m):
        items.append(m[0])
        return f"<x{len(items)}/>"

    return pat.sub(replace, text), items


def restore(text, items):
    if re.findall(r"<x\d+/>", text) != [f"<x{i+1}/>" for i in range(len(items))]:
        raise ValueError("A placeholder or tag changed. Review the source and retry.")
    if PROTECTED.search(re.sub(r"<x\d+/>", "", text)):
        raise ValueError("The model added formatting. Retry with a different model or setting.")
    return re.sub(r"<x(\d+)/>", lambda m: items[int(m[1])-1], text)


def clean(text, language="Albanian"):
    text = re.sub(r"^<think>.*?</think>", "", text.strip(), flags=re.S).strip()
    label = re.escape(language)
    labels = [label + " translation", "Translation", label]
    if language == "Albanian":
        labels.append("Përkthimi")
    text = re.sub(rf"^(?:{'|'.join(labels)}):\s*", "", text, flags=re.I)
    if not text or re.search(r"(?im)(?:<think>|\x60{3}|^(?:note|explanation|analysis|shënim):)", text):
        raise ValueError("Model returned commentary or empty text. Try another model.")
    return text


def parse_review(raw):
    data = json.loads(raw[raw.index("{"):raw.rindex("}")+1])
    notes = []
    for name in ("ambiguities", "conflicts", "alternatives", "grammar"):
        group = data.get(name, [])
        if isinstance(group, str):
            group = [group]
        for message in group or []:
            if isinstance(message, str) and message.strip() and message.lower().strip(". ") not in ("none", "n/a"):
                notes.append(dict(type=name, text=message))
    return data.get("translation"), notes


def agree(text):
    """Correct only explicit copular clauses with known participial adjectives.

    Apply before restoring tags and protected terms. Other patterns are flagged,
    since their syntactic subject may be different from the nearest noun.
    """
    pattern = re.compile(
        r"\b(ato|ata)( janë (?:shumë |mjaft |tepër )?të )"
        r"(lumtur|gëzuar|lodhur|shqetësuar|caktuar|interesuar|mërzitur|"
        r"përgatitur|kënaqur|habitur|frikësuar|zemëruar|punësuar|ftuar|"
        r"dashur|sigurt|gatshëm|gatshme)(a?)\b", re.I)

    def correct(m):
        feminine = m[1].lower() == "ato"
        stem = m[3]
        if stem.lower() in ("gatshëm", "gatshme"):
            adj = "gatshme" if feminine else "gatshëm"
        else:
            adj = stem.lower() + ("a" if feminine else "")
        return m[1] + m[2] + (adj.upper() if stem.isupper() else adj)

    return pattern.sub(correct, text)


def checks(req, translated, terms):
    result = []

    def flag(kind, msg):
        result.append(dict(type=kind, text=msg))

    original = req.primary.text
    refs = req.sources()
    if req.primary.language.lower() in ("english", "en"):
        senses = {"bank":"financial institution or riverbank", "duck":"a bird or the action of lowering the head",
                  "bat":"animal or sports equipment", "crane":"bird or lifting machine", "light":"brightness or low weight",
                  "right":"direction, entitlement or correctness", "match":"game, counterpart or matchstick",
                  "seal":"animal, stamp or closure", "charge":"fee, accusation or electrical charge",
                  "spring":"season, water source or coil"}
        for word, meanings in senses.items():
            if re.search(rf"\b{word}\b", original, re.I):
                flag("ambiguities", f"Check the intended meaning of “{word}” ({meanings}).")
        if req.settings.code=="sq" and re.search(r"\bi saw her duck\b", original, re.I):
            flag("alternatives", "For the bird, consider “Pashë rosën e saj.” For a quick movement, “E pashë tek u përkul.”")
        clue = pronoun_hint(req)
        if clue and not re.search(rf"\b{clue}\b", translated, re.I):
            flag("grammar", f"Check plural agreement. The secondary pronoun suggests “{clue}”.")
        if re.search(r"\byou(r|rs)?\b", original, re.I) and not refs and req.settings.code=="sq":
            flag("ambiguities", "English “you” can mean ti or ju. Confirm number and formality.")
        if re.search(r"\b(friend|doctor|teacher|colleague|sibling|cousin|they|their|nurse|partner)\b", original, re.I) and not re.search(r"\b(he|she|his|her)\b", original, re.I):
            flag("ambiguities", "Confirm the person’s gender. A noun’s grammatical gender alone is inconclusive.")
        pronouns = [set(re.findall(r"\b(lui|lei|él|ella|he|she)\b", s.text.lower())) for s in refs]
        pronouns.append(set(re.findall(r"\b(he|she)\b", original.lower())))
        if any(p & {"lui", "él", "he"} for p in pronouns) and any(p & {"lei", "ella", "she"} for p in pronouns):
            flag("conflicts", "Pronouns may disagree. Check the referent and possible polite forms.")
    numbers = lambda s: sorted(re.findall(r"\b\d+\b", s))
    if numbers(original) != numbers(translated):
        flag("conflicts", "Numbers in the output differ from the primary text. Verify values and any numbers written out.")
    for s in refs:
        if numbers(original) != numbers(s.text):
            flag("conflicts", f"Numbers differ in {s.language}. Keep the primary meaning.")
    if req.settings.code=="sq" and re.search(r"\b(?:ajo është i|ai është e|ata është|ato është|unë është|ne është|ata janë të lumtura|ato janë të lumtur)\b", translated, re.I):
        flag("grammar", "Check Albanian subject, verb and adjective agreement.")
    for term in terms:
        if term["kind"] == "Preferred" and term["target"].casefold() not in translated.casefold():
            flag("grammar", "Check preferred term or its inflection: " + term["target"])
    return result
