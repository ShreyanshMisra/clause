import os, uuid, logging, threading
from contextlib import asynccontextmanager
from pathlib import Path
from dotenv import load_dotenv

# Load backend/.env before any module reads env (VECTOR_BACKEND, GEMINI_API_KEY, etc.).
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from typing import Optional
import re
import app.state as state
import app.db as db
from app import security
from app.models import AnalysisResult, DeidentificationSummary, Metadata, Parties
from app.pdf_service import PdfRejected, load_pages, looks_like_pdf
from app.pii_service import redact
from app.redaction_map import RedactionSpan, restore
from app.analysis import analyze_document
from app.letter_service import render_letter_pdf
from app.ratelimit import SlidingWindowLimiter
from app.remedy import damages_rows

log = logging.getLogger("clause")

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PAGES = 20
# Cap on uploads held in memory awaiting/undergoing analysis. Payloads are evicted
# as soon as a result is persisted; this bounds the abandoned-upload case too.
MAX_INFLIGHT = int(os.environ.get("MAX_INFLIGHT_JOBS", 50))
_PRODUCTION = os.environ.get("ENV", "").lower() == "production"


def _build_services():
    """Build the generation LLM (adjudication + fast Gemini models) and the
    retrieval embedder (Cortex in snowflake mode, Gemini in local mode)."""
    from app.gemini_client import GeminiClient
    from app.llm_service import LLMService
    from app.vector_store import get_embedder
    llm = LLMService(GeminiClient.from_env(), fast_client=GeminiClient.fast_from_env())
    return llm, get_embedder()


def _llm():
    """Return the generation LLM, building it lazily if startup init was skipped
    (e.g. the key wasn't ready at boot). Guarantees a non-None service."""
    if state.llm is None:
        state.llm, state.embedder = _build_services()
    return state.llm


def _ensure_seeded() -> None:
    if not state.seeded:
        from app.bootstrap import seed_local_if_needed
        seed_local_if_needed(state.vector_store, state.embedder)
        state.seeded = True


def _init_services() -> None:
    """Warm everything a first request would otherwise pay for: the LLM clients, the
    statute index (precomputed vectors, so no API calls), and the spaCy/Presidio NER
    model. Runs on a background thread after the server binds, so /health answers
    immediately on a cold start. Every step tolerates failure and retries lazily."""
    try:
        if state.llm is None:
            state.llm, state.embedder = _build_services()
        _ensure_seeded()
    except Exception as exc:
        log.warning("Service init failed at startup: %s — will retry on first request", exc)
    try:
        from app.pii_service import _get_ner
        _get_ner()
    except Exception as exc:
        log.warning("NER warmup skipped: %s", exc)
    state.warm = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    threading.Thread(target=_init_services, name="warmup", daemon=True).start()
    yield


# Interactive API docs are handy locally but needn't be public in production.
app = FastAPI(title="Clause API", lifespan=lifespan,
              docs_url=None if _PRODUCTION else "/docs",
              redoc_url=None if _PRODUCTION else "/redoc",
              openapi_url=None if _PRODUCTION else "/openapi.json")
# The frontend normally proxies /api/* through its own origin (first-party cookie),
# so CORS only matters for direct cross-origin calls; those need credentials too.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in
                   os.environ.get("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
                   if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
def health():
    """Liveness plus non-sensitive runtime facts (handy for a cold-start check)."""
    from collections.abc import Sized
    store = state.vector_store
    return {"status": "ok", "warm": state.warm,
            "vector_backend": os.environ.get("VECTOR_BACKEND", "local").lower(),
            "statutes_loaded": len(store) if isinstance(store, Sized) else None}


# ── Client IP & rate limits ────────────────────────────────────────────────
def _client_ip(request: Request) -> str:
    """The end user's IP. Behind Render's proxy (and the Vercel rewrite in front of
    it), request.client is the proxy, which would put every user in one rate-limit
    bucket. The leftmost X-Forwarded-For entry is the original client; set
    TRUST_PROXY_HEADERS=false when running without a proxy."""
    if os.environ.get("TRUST_PROXY_HEADERS", "true").lower() in ("1", "true", "yes", "on"):
        fwd = request.headers.get("x-forwarded-for", "")
        first = fwd.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


# Brute-force guards: lock a targeted account after a few bad passwords, and cap
# failures from a single IP to blunt credential spraying. Both count *failures*
# only (a successful login clears them), so ordinary use never trips them.
_LOGIN_WINDOW = float(os.environ.get("LOGIN_LOCKOUT_WINDOW", 15 * 60))
_email_throttle = SlidingWindowLimiter(
    max_events=int(os.environ.get("LOGIN_MAX_FAILS_PER_EMAIL", 5)), window_seconds=_LOGIN_WINDOW)
_ip_throttle = SlidingWindowLimiter(
    max_events=int(os.environ.get("LOGIN_MAX_FAILS_PER_IP", 20)), window_seconds=_LOGIN_WINDOW)

# Abuse/cost guard for the expensive routes: counts *every* call per client IP,
# because each upload burns disk and each analyze/letter call spends LLM budget.
_COST_WINDOW = float(os.environ.get("COST_RATE_WINDOW", 60 * 60))
_upload_throttle = SlidingWindowLimiter(
    max_events=int(os.environ.get("UPLOAD_MAX_PER_WINDOW", 50)), window_seconds=_COST_WINDOW)
_analyze_throttle = SlidingWindowLimiter(
    max_events=int(os.environ.get("ANALYZE_MAX_PER_WINDOW", 50)), window_seconds=_COST_WINDOW)
_letter_throttle = SlidingWindowLimiter(
    max_events=int(os.environ.get("LETTER_MAX_PER_WINDOW", 30)), window_seconds=_COST_WINDOW)
_register_throttle = SlidingWindowLimiter(
    max_events=int(os.environ.get("REGISTER_MAX_PER_WINDOW", 10)), window_seconds=_COST_WINDOW)


def _cost_guard(limiter: SlidingWindowLimiter, ip: str, what: str) -> None:
    """Reject and record one call against a per-IP budget for an expensive route."""
    wait = limiter.retry_after(ip)
    if wait > 0:
        raise HTTPException(429, f"Too many {what}. Try again later.",
                            headers={"Retry-After": str(int(wait) + 1)})
    limiter.record(ip)


# ── Accounts ───────────────────────────────────────────────────────────────
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _norm_email(email: Optional[str]) -> Optional[str]:
    if not email:
        return None
    email = email.strip().lower()
    return email if _EMAIL_RE.match(email) else None


class Credentials(BaseModel):
    email: str
    password: str


def _validate(body: Credentials) -> str:
    email = _norm_email(body.email)
    if email is None:
        raise HTTPException(400, "Enter a valid email address")
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    return email


def _throttle_guard(email: str, ip: str) -> None:
    """Reject the request early if this account or IP is currently locked out."""
    for key, limiter in ((email, _email_throttle), (ip, _ip_throttle)):
        wait = limiter.retry_after(key)
        if wait > 0:
            raise HTTPException(429, "Too many failed attempts. Try again later.",
                                headers={"Retry-After": str(int(wait) + 1)})


def _session_response(email: str) -> JSONResponse:
    resp = JSONResponse({"email": email})
    security.set_session_cookie(resp, email)
    return resp


@app.post("/register")
def register(body: Credentials, request: Request):
    """Create an account explicitly (no silent sign-up on login, so a typo'd email
    gets an error instead of a fresh empty account). Sets the session cookie."""
    email = _validate(body)
    _cost_guard(_register_throttle, _client_ip(request), "sign-ups")
    if db.get_user(email) is not None:
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    db.create_user(email, security.hash_password(body.password))
    return _session_response(email)


@app.post("/login")
def login(body: Credentials, request: Request):
    """Verify an existing account's password and set the HttpOnly session cookie."""
    email = _validate(body)
    ip = _client_ip(request)
    _throttle_guard(email, ip)
    user = db.get_user(email)
    if (user is None or not user.get("password_hash")
            or not security.verify_password(body.password, user["password_hash"])):
        _email_throttle.record(email)
        _ip_throttle.record(ip)
        # Same message for unknown email and wrong password (no account enumeration).
        raise HTTPException(401, "Incorrect email or password")
    _email_throttle.reset(email)
    _ip_throttle.reset(ip)
    return _session_response(email)


@app.post("/logout")
def logout():
    resp = JSONResponse({"ok": True})
    security.clear_session_cookie(resp)
    return resp


@app.get("/me")
def me(request: Request):
    """The signed-in email, or null for a guest. Lets the UI restore a session after
    a reload without ever reading the (HttpOnly) token."""
    return {"email": security.email_from_request(request)}


@app.get("/cases")
def cases(request: Request):
    email = security.email_from_request(request)
    if email is None:
        raise HTTPException(401, "Sign in to view your cases")
    return {"cases": db.list_cases(email)}


def _authorize_case(file_id: str, request: Request) -> Optional[dict]:
    """Guard case-scoped endpoints against IDOR. A case with an owner may only be
    accessed by that owner; ownerless (guest) cases are reachable by anyone holding
    the unguessable file_id. We 404 on mismatch so we never confirm that another
    user's file_id exists."""
    case = db.get_case(file_id)
    if case is None:
        return None  # unknown to the DB; the endpoint's own 404 handling applies
    owner = case.get("user_email")
    if owner is not None and security.email_from_request(request) != owner:
        raise HTTPException(404, "Unknown file_id")
    return case


@app.delete("/cases/{file_id}")
def delete_case(file_id: str, request: Request):
    """Permanently delete a case: its DB row, stored PDF, and any in-memory state."""
    case = _authorize_case(file_id, request)
    if case is None:
        raise HTTPException(404, "Unknown file_id")
    db.delete_case(file_id)
    state.evict(file_id)
    return {"deleted": file_id}


# ── Upload & analysis ──────────────────────────────────────────────────────
def _trim_inflight() -> None:
    """Drop the oldest abandoned uploads once too many are held in memory."""
    idle = [fid for fid in state.redacted_pages
            if (job := state.registry.get(fid)) is None or job.status != "processing"]
    for fid in idle[: max(0, len(state.redacted_pages) - MAX_INFLIGHT + 1)]:
        state.evict(fid)


@app.post("/upload")
async def upload(request: Request, file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are accepted")
    _cost_guard(_upload_throttle, _client_ip(request), "uploads")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File exceeds 10MB")
    if not looks_like_pdf(data):
        raise HTTPException(400, "This file isn't a valid PDF.")
    file_id = uuid.uuid4().hex
    path = state.pdf_path(file_id)
    with open(path, "wb") as f:
        f.write(data)
    try:
        pages = load_pages(path, MAX_PAGES)
    except PdfRejected as exc:
        os.unlink(path)
        raise HTTPException(400, str(exc)) from exc
    # One placeholder registry for the whole document, so a person/address keeps the
    # same token on every page (required to restore metadata correctly).
    placeholders: dict[tuple[str, str], int] = {}
    page_redactions = [redact(p.text, placeholders) for p in pages]
    summary: dict[str, int] = {}
    for r in page_redactions:
        for k, v in r.summary.items():
            summary[k] = summary.get(k, 0) + v
    _trim_inflight()
    state.redacted_pages[file_id] = [r.redacted_text for r in page_redactions]
    state.redaction_spans[file_id] = [r.spans for r in page_redactions]
    filename = file.filename or "lease.pdf"
    state.registry.create(file_id, filename=filename)
    email = security.email_from_request(request)  # None for guest uploads
    db.create_case(file_id, email, filename, path, pii_summary=summary)
    total = sum(summary.values())
    return {"file_id": file_id, "filename": filename, "size": len(data),
            "pii_redacted": summary,
            "message": f"Protected {total} piece{'' if total == 1 else 's'} of personal information"}


_PLACEHOLDER = re.compile(r"\[[A-Z_]+_\d+\]")


def _restore_field(value: str, spans: list[RedactionSpan]) -> str:
    """Put real values back into an LLM-extracted field (it saw only placeholders);
    any token we can't map is dropped rather than shown to the user."""
    restored = restore(value or "", spans)
    return re.sub(r"\s{2,}", " ", _PLACEHOLDER.sub("", restored)).strip(" ,;")


def _extract_metadata(file_id: str) -> Optional[Metadata]:
    """Run metadata extraction once, on redacted text via the fast model, then
    restore parties server-side so the UI never shows `[PERSON_1]`-style tokens."""
    text = state.redacted_text(file_id)
    if not text:
        return None
    try:
        md = _llm().extract_metadata(text)
    except Exception as exc:
        log.warning("Metadata extraction failed for %s: %s", file_id, exc)
        return None
    spans = [s for page in state.redaction_spans.get(file_id, []) for s in page]
    p = md.parties
    return Metadata(
        parties=Parties(landlord=_restore_field(p.landlord, spans),
                        tenant=_restore_field(p.tenant, spans),
                        property=_restore_field(p.property, spans)),
        monthlyRent=_restore_field(md.monthlyRent, spans),
        leaseTerm=_restore_field(md.leaseTerm, spans),
        securityDeposit=_restore_field(md.securityDeposit, spans),
    )


def _run_analysis(file_id: str):
    try:
        llm = _llm()
        _ensure_seeded()
        # Step 1: metadata (feeds the statutory damages calculator and the letter).
        md = state.metadata_store.get(file_id) or _extract_metadata(file_id)
        if md is not None:
            state.metadata_store[file_id] = md
        # Step 2: clause analysis.
        result = analyze_document(file_id, state.pdf_path(file_id),
                                  state.redacted_pages.get(file_id, []),
                                  llm, state.embedder, state.vector_store, state.registry,
                                  metadata=md,
                                  redaction_spans=state.redaction_spans.get(file_id))
    except Exception as exc:
        log.exception("Analysis failed for %s", file_id)
        if state.registry.get(file_id) is not None:
            state.registry.update(file_id, status="failed", progress=0,
                                  message=f"Analysis failed: {exc}")
        # Persist it so the dashboard card doesn't show a perpetual "Analysing…".
        db.set_status(file_id, "failed")
        return
    if md is not None:
        result.documentMetadata = md
    summary = db.get_pii_summary(file_id)
    result.deidentificationSummary = DeidentificationSummary(
        redactedEntities=summary, totalRedacted=sum(summary.values()))
    db.save_result(file_id, result.model_dump())
    # Persisted: free the in-memory payloads. Status/document now come from the DB.
    state.evict(file_id)


class FileIdBody(BaseModel):
    file_id: str


@app.post("/analyze")
def analyze(body: FileIdBody, background: BackgroundTasks, request: Request):
    case = _authorize_case(body.file_id, request)
    if body.file_id not in state.redacted_pages:
        if case is not None and case["status"] == "completed":
            return {"file_id": body.file_id, "status": "completed"}
        if case is None:
            raise HTTPException(404, "Unknown file_id")
        raise HTTPException(409, "This upload has expired (the server restarted). "
                                 "Please upload the lease again.")
    job = state.registry.get(body.file_id)
    if job is not None and job.status == "processing":
        return {"file_id": body.file_id, "status": "processing"}  # already running
    _cost_guard(_analyze_throttle, _client_ip(request), "analysis requests")
    if job is None:
        state.registry.create(body.file_id, filename=(case or {}).get("filename") or "")
    state.registry.update(body.file_id, status="processing", progress=10,
                          message="Reading lease details…")
    db.set_status(body.file_id, "processing")
    background.add_task(_run_analysis, body.file_id)
    return {"file_id": body.file_id, "status": "processing"}


@app.get("/status/{file_id}")
def status(file_id: str, request: Request):
    _authorize_case(file_id, request)
    job = state.registry.get(file_id)
    if job is not None:
        return job.model_dump()
    # Finished (evicted) or re-opened after a restart: derive from the persisted row.
    case = db.get_case(file_id)
    if case is None:
        raise HTTPException(404, "Unknown file_id")
    st = case["status"]
    if st == "processing":  # process died mid-analysis; the in-memory job is gone
        st = "failed"
    messages = {"completed": "Analysis complete", "failed": "Analysis failed",
                "uploaded": "Uploaded"}
    return {"file_id": file_id, "status": st,
            "progress": 100 if st == "completed" else 0,
            "message": messages.get(st, st), "filename": case["filename"]}


def _stored_result(file_id: str) -> dict:
    stored = db.get_result(file_id)
    if stored is None:
        raise HTTPException(404, "Analysis not ready")
    return stored


@app.get("/document/{file_id}")
def document(file_id: str, request: Request):
    _authorize_case(file_id, request)
    return _stored_result(file_id)


@app.get("/pdf/{file_id}")
def pdf(file_id: str, request: Request):
    _authorize_case(file_id, request)
    path = state.pdf_path(file_id)
    if not os.path.exists(path):
        raise HTTPException(404, "PDF not found")
    return FileResponse(path, media_type="application/pdf")


class DemandLetterBody(BaseModel):
    file_id: str
    sender: dict = {}
    recipient: dict = {}


@app.post("/demand-letter")
def demand_letter(body: DemandLetterBody, request: Request):
    _authorize_case(body.file_id, request)
    result = AnalysisResult(**_stored_result(body.file_id))
    for who, party in (("Your", body.sender), ("Landlord", body.recipient)):
        if not str((party or {}).get("name") or "").strip():
            raise HTTPException(400, f"{who} name is required.")
    _cost_guard(_letter_throttle, _client_ip(request), "letter requests")
    from app.llm_service import FindingDraft
    drafts = [FindingDraft(quoted_text=h.quoted_text, page=h.page, category=h.category,
                           severity=h.severity.value, statute_citation=h.statute_citation,
                           explanation=h.explanation, damages_estimate=h.damages_estimate,
                           statute_id=h.statute_id, legal_reasoning=h.legal_reasoning,
                           damages_basis=h.damages_basis)
              for h in result.highlights]
    body_html = _llm().draft_demand_letter(drafts, body.sender, body.recipient)
    # The damages table is rendered deterministically (not by the LLM), with fixed
    # statutory remedies counted once per statute.
    rows = damages_rows([h.model_dump() for h in result.highlights])
    pdf_bytes = render_letter_pdf(body_html, title="Demand Letter", damages_rows=rows)
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=demand-letter.pdf"})


@app.get("/report/{file_id}")
def report(file_id: str, request: Request):
    """Export the analysis itself as a PDF report (no LLM call — rendered from the
    stored findings)."""
    _authorize_case(file_id, request)
    stored = _stored_result(file_id)
    from app.letter_service import render_report_pdf
    highlights = stored.get("highlights", [])
    pdf_bytes = render_report_pdf(highlights, damages_rows=damages_rows(highlights))
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=clause-report.pdf"})
