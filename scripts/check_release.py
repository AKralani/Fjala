"""Check the Git index, without reading local data or sending content anywhere."""
from pathlib import Path
import io
import re
import subprocess

ROOT = Path(__file__).resolve().parent.parent
BLOCKED = {".env",".venv",".runtime","node_modules","dist","data","subtitles","release",
           "__pycache__",".local",".pytest_cache"}
PRIVATE = {".sqlite",".sqlite3",".db",".zip",".gguf",".safetensors",".pem",".key",".log",".part"}
SECRET = re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
                    rb"(?:gh[pousr]_|github_pat_|sk-|hf_)[A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|"
                    rb"(?i:[A-Z]:[\\/]Users[\\/]|/(?:Users|home)/[^/]+/)")


def git(*args, input=None):
    return subprocess.check_output(["git", *args], cwd=ROOT, input=input)


def main():
    files = [Path(p.decode("utf8")) for p in git("ls-files","-z").split(b"\0") if p]
    required = {"LICENSE","README.md","requirements.txt","install.py","package-lock.json",
                "examples/dialogue.csv","backend/languages.json","src/main.tsx","launch.py"}
    problems = ["Missing " + f for f in sorted(required - {f.as_posix() for f in files})]
    candidates = []
    for f in files:
        if (BLOCKED.intersection(p.lower() for p in f.parts) or f.suffix.lower() in PRIVATE
                or f.name.startswith(".env.") or (f.suffix.lower()==".srt" and f.parent!=Path("examples"))):
            problems.append(f"Private file: {f}")
            continue
        if "\n" in str(f) or "\r" in str(f):
            problems.append("Unexpected newline in a filename")
            continue
        candidates.append(f)
    # Batch the lookups so a Windows check does not start two processes per file.
    def names(paths):
        return "".join(":" + p.as_posix() + "\n" for p in paths).encode()
    sizes = git("cat-file","--batch-check=%(objectsize)",input=names(candidates)).splitlines()
    text = []
    for f,size in zip(candidates,sizes,strict=True):
        if int(size) > 2 * 1024 * 1024:
            problems.append(f"Large file: {f}")
        elif f.suffix.lower() not in {".png",".jpg"}:
            text.append(f)
    data = io.BytesIO(git("cat-file","--batch",input=names(text)))
    for f in text:
        _,kind,size = data.readline().split()
        content = data.read(int(size))
        if kind!=b"blob" or data.read(1)!=b"\n":
            raise ValueError("Unexpected index entry")
        if SECRET.search(content):
            problems.append(f"Check for a credential or user path: {f}")
    if problems:
        raise SystemExit("\n".join(problems))
    print(f"Checked {len(files)} tracked files.")


if __name__ == "__main__":
    main()
