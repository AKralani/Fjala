from backend.files import Document, aligned
from backend.schema import Mapping
from backend.subtitles import align


def srt(entries, encoding="utf8"):
    content = "\r\n\r\n".join(
        f"{cue}\r\n00:00:{start} --> 00:00:{end}\r\n{text}"
        for cue, start, end, text in entries)
    return Document("track.srt", content.encode(encoding))


def test_srt_time_match_and_legacy_encoding():
    primary = srt([(1,"10,000","11,900","Hi!"), (2,"12,000","14,000","Goodbye.")])
    other = srt([(1,"09,000","09,900","Extra."), (2,"10,200","11,990","¡Hola!"),
                 (3,"12,050","14,100","<i>Adiós.</i>")], "cp1252")
    opts = Mapping(primary=dict(language="English",field="text",key="id"),
                   secondary=[dict(language="Spanish", field="text",key="id",file=1)],
                   settings=dict(provider="Ollama",url="http://localhost:11434"))
    rows = list(aligned([primary,other],opts))
    assert [row["secondary"][0]["text"] for _,row in rows] == ["¡Hola!", "Adiós."]
    assert other.render("", {1:"Mirë!"}).decode("utf8").count("Mirë!") == 1


def test_srt_ambiguous_split_dropped_and_reordered_cues_preserved():
    primary = srt([(1,"10,000","12,000","One."), (2,"12,000","14,000","Two."),
                   (3,"14,000","16,000","Three.")])
    other = srt([(4,"14,050","16,000","Tre."), (1,"10,000","14,000","Uno. Due.")])
    assert align(primary, other) == {2:(0,.987)}
