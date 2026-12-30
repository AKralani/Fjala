import hashlib
import zipfile
import pytest

import install


def test_digest_before_extraction(tmp_path,monkeypatch):
    runtime=tmp_path/".runtime"
    monkeypatch.setattr(install,"RUNTIME",runtime)
    archive=tmp_path/"runtime.zip"
    with zipfile.ZipFile(archive,"w") as z:
        z.writestr("llama-server.exe",b"example only")
        z.writestr("ggml.dll",b"fixture")
        z.writestr("original.gguf",b"must not overwrite")
    with pytest.raises(ValueError,match="checksum"):
        install.install_runtime(archive)
    assert not runtime.exists()
    runtime.mkdir()
    (runtime/"original.gguf").write_bytes(b"mine")
    monkeypatch.setattr(install,"DIGEST",hashlib.sha256(archive.read_bytes()).hexdigest())
    install.install_runtime(archive)
    assert (runtime/"original.gguf").read_bytes()==b"mine"
    assert (runtime/"llama-server.exe").is_file()
    (runtime/"ggml.dll").write_bytes(b"different")
    with pytest.raises(ValueError,match="Different runtime"):
        install.install_runtime(archive)
