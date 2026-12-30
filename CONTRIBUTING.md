# Contributing to Fjala

Use Python 3.13, Node.js 24 and npm. For development with an existing local model server, run `python install.py --external`. The installer uses the project’s `.venv` and `node_modules` folders.

## Development

Activate the virtual environment, then run `python launch.py --external --no-browser` for the backend and `npm run dev` in another terminal for the UI. The Vite server proxies API calls to port 8787. Use one backend worker. Set `FJALA_DB` to a test database to keep your own jobs separate.

- `src/` contains the React interface and subtitle checks.
- `backend/` handles translation, verification, file alignment, the model manager and local storage.
- `backend/languages.json` defines targets shared by the interface and backend.
- `examples/` contains original test dialogue. Columns named alternate1 and alternate2 intentionally contain mistakes. Never use those columns as translation references.

## Before proposing a change

Run these commands with the virtual environment active.

```sh
python -m pytest -q
npm test
npm run build
python scripts/check_release.py
```

The ordinary tests use temporary databases and simulated model and translation responses. Optional tests for installed models and private archives skip on a fresh checkout. Do not enable those in public CI. The index check runs in a Git checkout after staging. It reads tracked files without uploading them.

Add a regression test for changes to timing, file round-trips, language selection or caching. Keep examples small and original. For UI changes, use screenshots with sample data only. Describe what changed, how to reproduce the issue and which tests passed. Use [private reporting](SECURITY.md) for security issues.
