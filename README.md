# Clause

**Know what you're signing.** Clause reads a Massachusetts residential lease, flags clauses that break tenant law, pins each one to the exact sentence in the PDF, explains why using the statute's own words, and estimates what the tenant could recover. It can also draft a demand letter. Names, addresses and contact details are stripped on the server before any text reaches the AI model.

**Live demo: [clauselegal.vercel.app](https://clauselegal.vercel.app/).** Click **Try a sample lease** for an instant walkthrough with no sign-up, or upload your own lease as a guest.

![Split-screen results: the lease PDF with severity-colored highlights on the left, clause cards with legal reasoning on the right](docs/images/results.png)

> Clause is not a law firm and this is not legal advice. It is calibrated for Massachusetts residential leases only.

This is a lightweight rebuild of the original Clause, which was built at HackUMass with [@SonnyZhan](https://github.com/SonnyZhan), [@JineshwarNariani](https://github.com/JineshwarNariani) and [@sh1v-ansh](https://github.com/sh1v-ansh).

## How it works

```mermaid
flowchart LR
    A[PDF upload] --> B["PyMuPDF<br/>validate + extract text<br/>(magic bytes, encrypted,<br/>scanned-PDF checks)"]
    B --> C["Reversible redaction<br/>regex + spaCy/Presidio NER<br/>doc-wide placeholders"]
    C --> D["Hybrid retrieval<br/>cosine + keyword overlap<br/>local (default) | Snowflake"]
    D --> E["Gemini adjudication<br/>schema-constrained JSON<br/>per page group, 4 workers"]
    E --> F["Grounding guard<br/>drop findings whose statute<br/>wasn't retrieved; citation +<br/>statute text from corpus"]
    F --> G["Deterministic damages<br/>statutory formulas, once<br/>per statute"]
    G --> H["Coordinate restoration<br/>un-redact quote → PyMuPDF<br/>search_for → highlight rects"]
    H --> I[Results UI + WeasyPrint<br/>report / demand letter]
```

1. **Ingest.** The upload is checked for `%PDF-` magic bytes, corrupt or password-protected files, the 20-page cap, and image-only scans (fewer than 50 extracted characters). Each of these returns a clear 400 instead of a silent "0 issues".
2. **Redact.** PII is detected on the original text with a regex layer (SSNs, cards, phones, emails, street addresses, PO boxes) plus local spaCy/Presidio NER. Each value is replaced with a placeholder like `[PERSON_1]`. One placeholder registry is shared across all pages, so the same person keeps the same token throughout the document. Redaction runs entirely on our server.
3. **Retrieve.** Each group of pages is embedded and matched against a curated corpus of 23 Massachusetts sources: M.G.L. chapters 186, 239, 93A, 111 and 184, 105 CMR / 940 CMR regulations, the 2025 broker-fee law, and SJC case law. Ranking combines cosine similarity with a keyword-overlap boost.
4. **Adjudicate.** Gemini (`gemini-3.1-pro-preview`) gets the redacted chunk plus the candidate statutes and must return schema-constrained JSON. Each finding names a supporting statute ID, legal reasoning, severity rationale, a recommended action and a confidence score. Lease metadata (parties, rent, deposit) is extracted once by the fast model (`gemini-3.6-flash`), also from redacted text.
5. **Ground.** Any finding whose statute wasn't in the retrieved set is dropped. The citation and quoted statutory language come from *our* corpus, never from the model.
6. **Compute damages.** Where Massachusetts law fixes the remedy (treble the deposit under c.186 §15B, three months' rent under §14 and §18), the amount is computed in code from the extracted metadata. A fixed remedy counts **once per statute**, so two §15B clauses don't double-count.
7. **Locate.** The model quotes redacted text, so each quote is un-redacted with the stored spans and then located in the PDF. The search tries exact match, then normalized whitespace, then an anchor prefix, then a fuzzy word-run match. The UI never trusts model-supplied coordinates.
8. **Restore for display.** Placeholders in the extracted metadata are mapped back to real values on the server, so the user sees "Jordan Ellery", not `[PERSON_2]`. Demand-letter party details are never sent to the model: it drafts with `[SENDER_NAME]`-style tokens, which are filled in and HTML-escaped afterwards. The result then passes through an `nh3` allowlist sanitizer before WeasyPrint renders it, with all URL fetching blocked.

## Evaluation

Correctness claims are backed by tests that run in CI on every push:

| Check | What it measures | Gate |
|---|---|---|
| **PII recall** (`eval/runner.py`, `tests/test_eval_pii.py`) | Fraction of labeled PII strings removed across a hand-labeled dataset of lease snippets (names, addresses, phones, emails, SSNs, cards) | **≥ 90% in CI** (currently 100%, 24/24) |
| **Analysis precision/recall** (`eval/analysis_runner.py`) | Whether the pipeline flags the expected clauses with the right statute, scored by canonical citation | Oracle-LLM run must score 1.0 (tests grounding + citation canonicalization end to end, with no API calls); live model run is opt-in via `RUN_LIVE_EVAL=1`, recall ≥ 0.6 |
| **Grounding guard** | Findings citing statutes outside the retrieved set are dropped; IDs can't match inside longer numbers (`15` ≠ `150`) | unit tests |
| **Damages** | Statutory formulas, once-per-statute de-duplication, legacy rows | unit tests |
| **Security** | IDOR (another user's case → 404), login lockout, HttpOnly cookie sessions, upload validation, sanitizer allowlist, SSRF-blocked PDF rendering | API tests |

```bash
cd backend && python -m eval.runner          # PII recall report with any leaks listed
RUN_LIVE_EVAL=1 python -m pytest tests/test_eval_analysis.py   # live model eval (needs a key)
```

## Design decision: local vectors by default, Snowflake behind a switch

Retrieval sits behind a small `VectorStore` protocol with two implementations, selected by `VECTOR_BACKEND`:

- **`local` (default).** An in-memory hybrid index: cosine similarity over precomputed 768-dim `gemini-embedding-001` vectors, plus a keyword-overlap boost. The vectors ship in `app/data/ma_statutes_embeddings.json` (keyed by a SHA-256 of the corpus text and the embed model), so a cold boot loads the index in milliseconds with **zero embedding API calls**. If the corpus or model changes, it re-embeds in one batched call and caches the result.
- **`snowflake` (opt-in).** `VECTOR(FLOAT, 768)` + `VECTOR_COSINE_SIMILARITY`, with Cortex `EMBED_TEXT_768` for query embeddings. It stores the same fields (citation, tags, source URL) and applies the same keyword re-rank, so both backends retrieve identically.

For a curated corpus of roughly 23 to 500 statutes, local wins on every axis that matters here: sub-millisecond retrieval, no infrastructure cost, no network hop on the hot path, and better lexical recall on legal terms of art like "escrow" or "notice to quit". A warehouse earns its keep only once the corpus grows into tens of thousands of documents, for example multi-state coverage or full case law. At that point you flip one env var, and nothing else in the pipeline changes. The Snowflake connector is an optional install (`requirements-snowflake.txt`), so the default Docker image doesn't carry it.

## Privacy model

- Raw PDFs are uploaded to the backend and stored so a case can be reopened. They are **not** sent to the model.
- Only redacted text reaches Gemini. Redaction is local (regex + spaCy), with no third-party PII service.
- Every result shows a redaction audit, for example "Removed before AI analysis: 3 names, 2 addresses, 1 phone number, 1 email".
- Users can permanently delete a case (database row + PDF) from the results page.
- Sessions use an HttpOnly, SameSite=Lax cookie (Secure in production), so page scripts never see the token. The frontend proxies `/api/*` to the backend, which keeps the cookie first-party.

## Quickstart (zero infrastructure)

Requirements: Python 3.13, Node 20, a [Gemini API key](https://aistudio.google.com/apikey).

```bash
# Backend: local vector backend, SQLite, no external services besides Gemini
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env               # set GEMINI_API_KEY and SECRET_KEY
python -m app.seed_statutes --write-embeddings   # one-time: precompute corpus vectors
uvicorn app.main:app --reload      # http://localhost:8000/docs

# Frontend (proxies /api/* to BACKEND_URL)
cd ../frontend
npm install
BACKEND_URL=http://localhost:8000 npm run dev    # http://localhost:3000
```

Tests and checks: `cd backend && pytest -q && ruff check . && mypy app`; `cd frontend && npx eslint src && npm run build`.

The instant sample at `/results/sample` is static. `python -m scripts.build_sample` regenerates it: a fictional lease PDF plus a result produced through the real redaction, grounding, damages and highlight-location code. Add `--live` to run the full Gemini pipeline.

### Optional: Snowflake backend

```bash
pip install -r requirements-snowflake.txt
# run snowflake_setup.sql in your account, set SNOWFLAKE_* in .env, then:
VECTOR_BACKEND=snowflake python -m app.seed_statutes   # idempotent; safe to re-run
```

## Deploy

- **Backend → Render** (`backend/render.yaml`, Docker, free plan). Set `GEMINI_API_KEY`. `SECRET_KEY` is generated by the blueprint, so sessions survive restarts. `ENV=production` hides `/docs` and marks the cookie Secure. Uvicorn binds immediately, and NER and index warmup run on a background thread, so `/health` answers right away on a cold start. The free plan's disk is ephemeral: accounts and cases reset on restart, and the UI says so. Attach a disk and set `DATA_DIR` for durability.
- **Frontend → Vercel.** Set `BACKEND_URL` to the Render URL and optionally `NEXT_PUBLIC_SITE_URL` for OpenGraph links. The landing and login pages ping `/health` on load, so the backend starts waking before the visitor clicks anything.

## Tech stack

- **Backend:** FastAPI, Gemini via `google-genai`, PyMuPDF, spaCy + Presidio, SQLite, WeasyPrint, nh3. Snowflake Cortex is optional.
- **Frontend:** Next.js 16 (App Router), React 19, Tailwind v4, `react-pdf-highlighter` on pdf.js 4.4.
