from app.gemini_client import GeminiClient


class FakeGen:
    def __init__(self, text, fail_with_schema=False):
        self._text = text; self.calls = []; self._fail = fail_with_schema
    def __call__(self, prompt, config):
        self.calls.append(config)
        if self._fail and "response_json_schema" in config:
            raise ValueError("schema unsupported")
        return self._text


def test_generate_json_parses_fenced_block():
    client = GeminiClient(generate_fn=FakeGen('```json\n{"a": 1}\n```'))
    assert client.generate_json("p") == {"a": 1}


def test_generate_json_returns_empty_on_garbage():
    client = GeminiClient(generate_fn=FakeGen("not json at all"))
    assert client.generate_json("p") == {}


def test_generate_json_passes_schema_to_model():
    gen = FakeGen('{"ok": true}')
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}
    assert GeminiClient(generate_fn=gen).generate_json("p", schema=schema) == {"ok": True}
    cfg = gen.calls[-1]
    assert cfg["response_json_schema"] == schema
    assert cfg["response_mime_type"] == "application/json"
    assert cfg["temperature"] == 0


def test_generate_json_without_schema_omits_schema_config():
    gen = FakeGen('{"ok": true}')
    GeminiClient(generate_fn=gen).generate_json("p")
    assert "response_json_schema" not in gen.calls[-1]


def test_generate_json_retries_without_schema_when_rejected():
    gen = FakeGen('{"ok": true}', fail_with_schema=True)
    assert GeminiClient(generate_fn=gen).generate_json("p", schema={"type": "object"}) == {"ok": True}
    assert len(gen.calls) == 2


def test_embed_uses_batch_function():
    client = GeminiClient(embed_fn=lambda texts: [[float(len(t))] for t in texts])
    assert client.embed("abc") == [3.0]
    assert client.embed_many(["a", "bb"]) == [[1.0], [2.0]]


def test_embed_model_name_strips_legacy_prefix(monkeypatch):
    from app.gemini_client import embed_model_name
    monkeypatch.setenv("GEMINI_EMBED_MODEL", "models/gemini-embedding-001")
    assert embed_model_name() == "gemini-embedding-001"


def test_sdk_client_targets_v1beta_for_preview_models():
    """The SDK defaults to v1, which 404s on preview models like gemini-3.1-pro-preview."""
    from app.gemini_client import _sdk_client
    assert _sdk_client(api_key="test")._api_client._http_options.api_version == "v1beta"
