"""The UI and backend share a fixed set of target languages."""
import json
from pathlib import Path

CODES = json.loads(Path(__file__).with_name("languages.json").read_text("utf8"))


def supported(name):
    if name not in CODES:
        raise ValueError("Choose a supported target language.")
    return name
