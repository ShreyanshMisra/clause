# Clause

FastAPI in `backend/` (Python 3.13), Next.js in `frontend/` (Node 20).

## Checks

- Backend, from `backend/`: `pytest -q`, `ruff check .`, `mypy app`.
- Frontend, from `frontend/`: `npx eslint src`, `npm run build`.

## What the code doesn't show

- Keep `pdfjs-dist` at 4.4.168. It has to match `react-pdf-highlighter` and the worker in `frontend/public/pdf.worker.min.mjs`.
- Never use coordinates from the model. It returns quoted text and a page number, and the server finds that text on that page.
- Only redacted text may reach Gemini. Pass one placeholder dict to `redact()` for the whole document, or names can't be restored.
- After changing `ma_statutes.json`, run `python -m app.seed_statutes --write-embeddings`. It needs `GEMINI_API_KEY`.
- Render's free disk is wiped on restart, so accounts and uploads there are temporary.
