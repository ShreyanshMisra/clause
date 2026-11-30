from app.vector_store import get_vector_store, LocalVectorStore, SnowflakeVectorStore

def test_factory_returns_local_by_default(monkeypatch):
    monkeypatch.setenv("VECTOR_BACKEND", "local")
    assert isinstance(get_vector_store(), LocalVectorStore)

def test_snowflake_search_builds_cosine_query():
    captured = {}
    class FakeCursor:
        def execute(self, sql, params=None):
            captured["sql"] = sql; captured["params"] = params
        def fetchall(self):
            return [("a", "186", "15B", "Deposits", "security deposit text",
                     "", '["deposit"]', "https://x", 0.5),
                    ("b", "105", "410.180", "Heat", "heating text",
                     "105 CMR 410.180", '["heat"]', "", 0.49)]
        def close(self): pass
    class FakeConn:
        closed = False
        def cursor(self): return FakeCursor()
        def close(self): FakeConn.closed = True
    store = SnowflakeVectorStore(conn_factory=lambda: FakeConn())
    results = store.search([0.1, 0.2, 0.3], k=2, query_text="heating heat")
    assert "VECTOR_COSINE_SIMILARITY" in captured["sql"]
    # Keyword boost re-ranks "heat" above the marginally closer vector hit.
    assert results[0].id == "b" and results[0].citation == "105 CMR 410.180"
    assert results[1].topic_tags == ["deposit"] and results[1].source_url == "https://x"
    assert FakeConn.closed  # connection is released, not leaked


def test_snowflake_seed_is_idempotent_and_stores_citation():
    from app.vector_store import Statute
    sqls = []
    class FakeCursor:
        def execute(self, sql, params=None): sqls.append((sql, params))
        def close(self): pass
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def close(self): pass
    store = SnowflakeVectorStore(conn_factory=lambda: FakeConn())
    store.seed([Statute(id="x", chapter="105", section="410.180", title="Heat", text="t",
                        embedding=[0.1, 0.2], citation="105 CMR 410.180", topic_tags=["heat"])])
    assert sqls[0][0].startswith("DELETE FROM")
    assert "citation" in sqls[1][0] and "105 CMR 410.180" in sqls[1][1]


def test_cortex_embedder_uses_one_connection_per_thread():
    import threading
    from app.vector_store import CortexEmbedder
    opened = []
    class FakeCursor:
        def execute(self, sql, params=None): pass
        def fetchone(self): return ([0.1, 0.2],)
        def close(self): pass
    class FakeConn:
        def __init__(self): opened.append(self)
        def cursor(self): return FakeCursor()
    emb = CortexEmbedder(conn_factory=FakeConn)
    emb.embed("a"); emb.embed("b")
    t = threading.Thread(target=lambda: emb.embed("c")); t.start(); t.join()
    assert len(opened) == 2
