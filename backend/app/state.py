"""Process-local state for in-flight jobs.

Only what an analysis job needs while it runs lives here (redacted text, spans,
metadata). Once a result is persisted to SQLite, `evict()` drops the payloads so
memory stays flat on a 512MB instance; finished cases are always served from the DB.
"""
from app.jobs import JobRegistry
from app.models import Metadata
from app.redaction_map import RedactionSpan
from app.vector_store import get_vector_store
from app.llm_service import LLMService
import app.db as db

registry = JobRegistry()
vector_store = get_vector_store()
llm: LLMService | None = None  # generation LLM (Gemini); set on startup or by tests
embedder = None                 # retrieval embedder (Cortex in snowflake mode, Gemini in local)
seeded: bool = False
warm: bool = False              # startup warmup (LLM clients, statutes, NER) finished

redacted_pages: dict[str, list[str]] = {}  # file_id -> per-page redacted text
metadata_store: dict[str, Metadata] = {}   # file_id -> Metadata (restored, display-ready)
# file_id -> per-page RedactionSpans, so highlighting can map a redacted quote
# back to the original PDF text (see app.redaction_map.restore).
redaction_spans: dict[str, list[list[RedactionSpan]]] = {}


def redacted_text(file_id: str) -> str | None:
    pages = redacted_pages.get(file_id)
    return "\n".join(pages) if pages is not None else None


def evict(file_id: str) -> None:
    """Forget a job's in-memory payloads (after persistence, or on delete)."""
    redacted_pages.pop(file_id, None)
    metadata_store.pop(file_id, None)
    redaction_spans.pop(file_id, None)
    registry.remove(file_id)


def pdf_path(file_id: str) -> str:
    """Persistent location for an uploaded PDF (survives restarts so
    dashboard cases can be re-opened)."""
    return db.upload_path(file_id)
