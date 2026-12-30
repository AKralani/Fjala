import pytest
from backend.verification import agree


@pytest.mark.parametrize("text, expected", [
    ("Ato janë të lumtur.", "Ato janë të lumtura."),
    ("Ata janë shumë të lodhura.", "Ata janë shumë të lodhur."),
    ("Ato janë të gatshëm.", "Ato janë të gatshme."),
    ("Fëmijët janë të lumtur.", "Fëmijët janë të lumtur."),
    ("Ato janë të lumtura.", "Ato janë të lumtura."),
])
def test_plural_agreement(text, expected):
    assert agree(text) == expected
