"""Statute corpus loading, embedding, and the precomputed-embeddings artifact.

`app/data/ma_statutes_embeddings.json` stores the corpus vectors so a local-mode
boot needs zero embedding API calls. It is keyed by a hash of the exact text that
gets embedded plus the embed model/dimension; if either changes, the app falls back
to embedding live (in batches) and caches the result under DATA_DIR.

Refresh the committed artifact after editing the corpus or switching models:

    python -m app.seed_statutes --write-embeddings      # needs GEMINI_API_KEY

Seed a Snowflake table (VECTOR_BACKEND=snowflake, Cortex embeddings):

    python -m app.seed_statutes
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Optional

from app.vector_store import Statute, get_vector_store, get_embedder

_DIR = Path(__file__).parent / "data"
_DATA = _DIR / "ma_statutes.json"
EMBEDDINGS_FILE = _DIR / "ma_statutes_embeddings.json"
_BATCH = 100  # Gemini embed_content accepts up to 100 inputs per call


def load_corpus() -> list[dict]:
    return json.loads(_DATA.read_text())


def embed_text(item: dict) -> str:
    # Fold title + topic tags into the embedded text so lexical topic cues
    # (e.g. "deposit", "retaliation") strengthen retrieval.
    return f"{item['title']}. {' '.join(item.get('topic_tags', []))}. {item['text']}"


def corpus_sha256(items: list[dict]) -> str:
    payload = json.dumps([[it["id"], embed_text(it)] for it in items], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _to_statute(it: dict, emb: list[float]) -> Statute:
    return Statute(id=it["id"], chapter=it["chapter"], section=it["section"],
                   title=it["title"], text=it["text"], embedding=emb,
                   topic_tags=it.get("topic_tags", []), source_url=it.get("source_url", ""),
                   citation=it.get("citation", ""))


def embed_corpus(items: list[dict], embedder) -> list[list[float]]:
    """Embed every corpus entry, batched when the embedder supports it."""
    texts = [embed_text(it) for it in items]
    if hasattr(embedder, "embed_many"):
        out: list[list[float]] = []
        for i in range(0, len(texts), _BATCH):
            out.extend(embedder.embed_many(texts[i:i + _BATCH]))
        return out
    return [embedder.embed(t) for t in texts]


def build_statutes(items: list[dict], embedder) -> list[Statute]:
    return [_to_statute(it, emb) for it, emb in zip(items, embed_corpus(items, embedder),
                                                     strict=True)]


# ── Precomputed vectors ────────────────────────────────────────────────────
def _artifact(items: list[dict], vectors: list[list[float]], model: str) -> dict:
    return {"corpus_sha256": corpus_sha256(items), "embed_model": model,
            "dim": len(vectors[0]) if vectors else 0,
            "vectors": {it["id"]: v for it, v in zip(items, vectors, strict=True)}}


def _load_matching(path: Path, items: list[dict], model: str) -> Optional[list[list[float]]]:
    """Vectors from `path` if it matches this corpus + model exactly, else None."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if data.get("corpus_sha256") != corpus_sha256(items) or data.get("embed_model") != model:
        return None
    vecs = data.get("vectors", {})
    if not all(it["id"] in vecs for it in items):
        return None
    return [vecs[it["id"]] for it in items]


def _cache_path() -> Path:
    import app.db as db
    return Path(db.DATA_DIR) / "statute_embeddings_cache.json"


def load_statutes(embedder, model: Optional[str] = None) -> tuple[list[Statute], str]:
    """Corpus statutes with vectors, preferring (1) the committed artifact, then
    (2) a DATA_DIR cache, then (3) live batch embedding (written to the cache).
    Returns (statutes, source) where source is "precomputed" | "cache" | "live"."""
    from app.gemini_client import embed_model_name
    items = load_corpus()
    model = model or embed_model_name()
    for path, source in ((EMBEDDINGS_FILE, "precomputed"), (_cache_path(), "cache")):
        vectors = _load_matching(path, items, model)
        if vectors is not None:
            return [_to_statute(it, v) for it, v in zip(items, vectors, strict=True)], source
    vectors = embed_corpus(items, embedder)
    try:
        cache = _cache_path()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(_artifact(items, vectors, model)))
    except OSError:
        pass  # caching is best-effort
    return [_to_statute(it, v) for it, v in zip(items, vectors, strict=True)], "live"


def write_embeddings() -> None:
    from app.gemini_client import GeminiClient, embed_model_name
    items = load_corpus()
    vectors = embed_corpus(items, GeminiClient.from_env())
    EMBEDDINGS_FILE.write_text(json.dumps(_artifact(items, vectors, embed_model_name())) + "\n")
    print(f"Wrote {len(vectors)} vectors ({len(vectors[0])}-dim, {embed_model_name()}) "
          f"to {EMBEDDINGS_FILE}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write-embeddings", action="store_true",
                        help="regenerate the committed local-mode embeddings artifact")
    args = parser.parse_args()
    if args.write_embeddings:
        write_embeddings()
        return
    # Uses Cortex embeddings when VECTOR_BACKEND=snowflake, Gemini embeddings when local.
    statutes = build_statutes(load_corpus(), get_embedder())
    get_vector_store().seed(statutes)
    print(f"Seeded {len(statutes)} statutes into {os.environ.get('VECTOR_BACKEND', 'local')} store.")


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    main()
