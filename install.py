"""Install dependencies inside the project. No global package changes or weights."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import venv
import zipfile

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
URL = ("https://github.com/ggml-org/llama.cpp/releases/download/b13721/"
       "llama-b13721-bin-win-vulkan-x64.zip")
DIGEST = "3f70ff3e095674ff18579206c09eaf1a19f662b59fdea535fca6d7a589bdc2f5"


def install_runtime(archive):
    with archive.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != DIGEST:
            raise ValueError("llama.cpp checksum mismatch. No files installed.")
    RUNTIME.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        files = [name for name in bundle.namelist() if Path(name).name == name
                 and (name.endswith(".dll") or name.startswith("LICENSE") or name == "llama-server.exe")]
        if "llama-server.exe" not in files:
            raise ValueError("The archive has no model server.")
        # Publish the executable last so interrupted installations can be retried.
        for name in sorted(files, key=lambda n: n == "llama-server.exe"):
            dest = RUNTIME / name
            if dest.exists():
                if dest.is_symlink() or dest.read_bytes() != bundle.read(name):
                    raise ValueError(f"Different runtime file already present: {name}. Move it aside first.")
                continue
            with bundle.open(name) as source, dest.open("xb") as target:
                shutil.copyfileobj(source, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external", action="store_true", help="Skip the Windows llama.cpp runtime")
    options = parser.parse_args()
    os.chdir(ROOT)
    if sys.version_info[:2] != (3, 13):
        raise SystemExit("Use Python 3.13 from https://www.python.org/downloads/")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm or not shutil.which("node") or int(subprocess.check_output(
            ["node", "-p", "process.versions.node.split('.')[0]"])) < 24:
        raise SystemExit("Install Node.js 24 with npm from https://nodejs.org/")
    python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.exists():
        print("Creating the local Python environment…", flush=True)
        venv.create(ROOT / ".venv", with_pip=True)
    subprocess.run([str(python), "-m", "pip", "install", "--only-binary=:all:", "-r", "requirements.txt"], check=True)
    subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], check=True)
    subprocess.run([npm, "run", "build"], check=True)
    if options.external or os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64"):
        print("Use your own local provider. The bundled server requires Windows x64.")
    elif (RUNTIME / "llama-server.exe").is_file():
        print("Keeping your existing llama.cpp installation.")
    else:
        with tempfile.TemporaryDirectory() as temp:
            archive = ROOT / "runtime.zip"
            if not archive.exists():
                print("Downloading the Windows Vulkan runtime from llama.cpp…", flush=True)
                archive = Path(temp) / "runtime.zip"
                with urllib.request.urlopen(URL, timeout=90) as src, archive.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
            install_runtime(archive)
            print("Installed llama.cpp. Use Models to add a GGUF file.")


if __name__ == "__main__":
    main()
