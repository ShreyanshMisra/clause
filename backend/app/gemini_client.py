"""Thin wrapper over the `google-genai` SDK.

Exposes the small surface the app needs — `generate_json`, `generate_text`,
`embed`, `embed_many` — so the rest of the code (and the tests, via fakes) never
touch the SDK directly.
"""
import json, os, re
from typing import Any, Callable, Optional

_FENCE = re.compile(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", re.DOTALL)

# Hard per-request timeout (seconds) so a slow/hanging model can never stall analysis.
_TIMEOUT = int(os.environ.get("GEMINI_TIMEOUT", "60"))
# Deterministic sampling by default — consistency matters more than variety for
# legal analysis, so we pin temperature to 0 unless explicitly overridden.
_TEMPERATURE = float(os.environ.get("GEMINI_TEMPERATURE", "0"))

DEFAULT_MODEL = "gemini-3.1-pro-preview"
DEFAULT_FAST_MODEL = "gemini-3.6-flash"
DEFAULT_EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768


def embed_model_name() -> str:
    """Configured embedding model, normalized (the legacy SDK wanted a `models/` prefix)."""
    name = os.environ.get("GEMINI_EMBED_MODEL", DEFAULT_EMBED_MODEL)
    return name.removeprefix("models/")


def _sdk_client(api_key: Optional[str] = None):
    from google import genai
    from google.genai import types
    # The SDK defaults to API v1, where preview models (e.g. gemini-3.1-pro-preview)
    # and JSON-schema output aren't served; v1beta carries both.
    return genai.Client(api_key=api_key or os.environ["GEMINI_API_KEY"],
                        http_options=types.HttpOptions(
                            timeout=_TIMEOUT * 1000,
                            api_version=os.environ.get("GEMINI_API_VERSION", "v1beta")))


class GeminiClient:
    """`generate_fn(prompt, config_dict) -> str` does one generation call;
    `embed_fn(texts) -> list[list[float]]` embeds a batch. Both are injectable for tests."""

    def __init__(self, generate_fn: Optional[Callable[[str, dict], str]] = None,
                 embed_fn: Optional[Callable[[list[str]], list[list[float]]]] = None) -> None:
        self._generate_fn = generate_fn
        self._embed_fn = embed_fn

    @classmethod
    def _build(cls, model: str, with_embedder: bool) -> "GeminiClient":
        from google.genai import types
        sdk = _sdk_client()

        def generate_fn(prompt: str, config: dict) -> str:
            resp = sdk.models.generate_content(
                model=model, contents=prompt, config=types.GenerateContentConfig(**config))
            return resp.text or ""

        embed_fn = None
        if with_embedder:
            embed_model = embed_model_name()

            def embed_fn(texts: list[str]) -> list[list[float]]:
                resp = sdk.models.embed_content(
                    model=embed_model, contents=texts,
                    config=types.EmbedContentConfig(output_dimensionality=EMBED_DIM))
                return [list(e.values or []) for e in (resp.embeddings or [])]

        return cls(generate_fn=generate_fn, embed_fn=embed_fn)

    @classmethod
    def from_env(cls) -> "GeminiClient":
        """Adjudication model (GEMINI_MODEL) plus the embedder."""
        return cls._build(os.environ.get("GEMINI_MODEL", DEFAULT_MODEL), with_embedder=True)

    @classmethod
    def fast_from_env(cls) -> "GeminiClient":
        """Cheap/fast model (GEMINI_FAST_MODEL) for extraction steps like metadata.
        Generation only — no embedder."""
        return cls._build(os.environ.get("GEMINI_FAST_MODEL", DEFAULT_FAST_MODEL),
                          with_embedder=False)

    # ── Embeddings ──────────────────────────────────────────────────────
    def embed_many(self, texts: list[str]) -> list[list[float]]:
        if self._embed_fn is None:
            raise RuntimeError("GeminiClient has no embedder; build it via from_env()")
        return self._embed_fn(texts)

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    # ── Generation ──────────────────────────────────────────────────────
    def _generate(self, prompt: str, extra: Optional[dict] = None) -> str:
        if self._generate_fn is None:
            raise RuntimeError("GeminiClient has no generation model")
        config: dict[str, Any] = {"temperature": _TEMPERATURE}
        if extra:
            config.update(extra)
        return self._generate_fn(prompt, config)

    def generate_json(self, prompt: str, schema: Optional[dict] = None) -> dict:
        """Generate JSON. When `schema` (standard JSON Schema) is given, ask for
        schema-constrained output; always fall back to parsing a fenced/raw JSON
        block so models or paths that ignore the schema still work."""
        config: Optional[dict] = None
        if schema is not None:
            config = {"response_mime_type": "application/json", "response_json_schema": schema}
        try:
            raw = self._generate(prompt, config)
        except Exception:
            # A model that rejects the schema config shouldn't break analysis —
            # retry prompt-only and lean on the fenced-JSON parser below.
            if config is None:
                raise
            raw = self._generate(prompt)
        m = _FENCE.search(raw)
        candidate = m.group(1) if m else raw.strip()
        try:
            parsed = json.loads(candidate)
            return parsed if isinstance(parsed, dict) else {"findings": parsed}
        except json.JSONDecodeError:
            return {}

    def generate_text(self, prompt: str) -> str:
        return self._generate(prompt)
