import logging
import os
import threading
from app.seed_statutes import load_statutes
from app.vector_store import LocalVectorStore

_lock = threading.Lock()
log = logging.getLogger(__name__)


def seed_local_if_needed(store, embedder) -> None:
    """Load the statute corpus into the in-memory store (local mode only).

    Uses precomputed vectors when they match the corpus + embed model, so a normal
    boot makes zero embedding API calls. Safe to call concurrently (startup thread
    and a first analysis can race)."""
    if os.environ.get("VECTOR_BACKEND", "local").lower() != "local":
        return
    if not isinstance(store, LocalVectorStore):
        return
    with _lock:
        if len(store) > 0:
            return  # already seeded — don't clobber existing statutes (e.g. test fixtures)
        statutes, source = load_statutes(embedder)
        store.seed(statutes)
        log.info("Seeded %d statutes (%s vectors)", len(statutes), source)
