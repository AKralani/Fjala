import json
from fastapi.testclient import TestClient
from backend.main import app
from backend import jobs
from backend.providers import Compatible


def test_batch_from_upload_to_export(tmp_path, monkeypatch):
    monkeypatch.setenv("FJALA_DB", str(tmp_path/"test.db"))
    monkeypatch.setattr(jobs.workers, "submit", lambda action, job: action(job))
    def generate(self, model, prompt, structured):
        assert "Ciao" in prompt
        return "Tungjatjeta!"
    monkeypatch.setattr(Compatible, "generate", generate)
    files = [("files", ("primary.json", b'{"welcome":{"en":"Hi!","it":"Ciao!"}}', "application/json"))]
    with TestClient(app) as client:
        meta = client.post("/api/inspect", files=files).json()[0]
        assert meta["key"] == "$key"
        opts = dict(primary=dict(language="English", field="en", key="$key"),
                    secondary=[dict(language="Italian", field="it")],
                    settings=dict(mode="Fast", provider="LM Studio", model="test", url="http://localhost:1234/v1"))
        r = client.post("/api/jobs", data={"mapping":json.dumps(opts)}, files=files)
        assert r.status_code == 200
        assert client.get("/api/jobs").json()[0]["done"] == 1
        out = client.get(f"/api/jobs/{r.json()}/export")
        assert out.json() == {"welcome":{"en":"Hi!", "it":"Ciao!", "sq":"Tungjatjeta!"}}
