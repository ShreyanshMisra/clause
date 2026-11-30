from app.bootstrap import seed_local_if_needed
from app.vector_store import LocalVectorStore

class FakeLLM:
    def embed(self, text): return [1.0, 2.0, 3.0]

def test_seed_local_populates_store(monkeypatch):
    monkeypatch.setenv("VECTOR_BACKEND", "local")
    store = LocalVectorStore()
    seed_local_if_needed(store, FakeLLM())
    results = store.search([1.0, 2.0, 3.0], k=3)
    assert len(results) >= 1


def test_precomputed_vectors_skip_embedding_calls(monkeypatch, tmp_path):
    """A matching artifact means zero embedding API calls on boot."""
    import json
    import app.seed_statutes as ss
    items = ss.load_corpus()
    art = tmp_path / "emb.json"
    art.write_text(json.dumps(ss._artifact(items, [[0.5, 0.5]] * len(items), "m1")))
    monkeypatch.setattr(ss, "EMBEDDINGS_FILE", art)

    class NoCalls:
        def embed(self, t): raise AssertionError("should not embed")
        def embed_many(self, t): raise AssertionError("should not embed")
    statutes, source = ss.load_statutes(NoCalls(), model="m1")
    assert source == "precomputed" and len(statutes) == len(items)
    assert statutes[0].embedding == [0.5, 0.5]


def test_stale_artifact_falls_back_to_live_batch_and_caches(monkeypatch, tmp_path):
    import json
    import app.db as db
    import app.seed_statutes as ss
    items = ss.load_corpus()
    art = tmp_path / "emb.json"
    art.write_text(json.dumps(ss._artifact(items, [[0.5]] * len(items), "old-model")))
    monkeypatch.setattr(ss, "EMBEDDINGS_FILE", art)
    monkeypatch.setattr(db, "DATA_DIR", str(tmp_path / "store"))
    batches = []

    class Batch:
        def embed_many(self, texts):
            batches.append(len(texts)); return [[1.0]] * len(texts)
    statutes, source = ss.load_statutes(Batch(), model="new-model")
    assert source == "live" and batches == [len(items)]  # one batched call
    _, source2 = ss.load_statutes(Batch(), model="new-model")
    assert source2 == "cache" and batches == [len(items)]


def test_committed_artifact_matches_corpus_if_present():
    """Guard: editing the corpus without regenerating vectors would silently
    trigger live embedding on every boot."""
    import json
    import pytest
    import app.seed_statutes as ss
    if not ss.EMBEDDINGS_FILE.exists():
        pytest.skip("precomputed embeddings not generated yet")
    data = json.loads(ss.EMBEDDINGS_FILE.read_text())
    assert data["corpus_sha256"] == ss.corpus_sha256(ss.load_corpus()), \
        "corpus changed: run `python -m app.seed_statutes --write-embeddings`"
    assert data["dim"] == 768
