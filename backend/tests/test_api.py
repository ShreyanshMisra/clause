from pathlib import Path
from fastapi.testclient import TestClient
import app.state as state
from app.main import app
from app.vector_store import LocalVectorStore, Statute
from app.llm_service import LLMService

FIX = Path(__file__).parent / "fixtures" / "sample-lease.pdf"

class FakeClient:
    def embed(self, text): return [1.0, 0.0, 0.0]
    def generate_json(self, prompt, schema=None):
        if "metadata" in prompt.lower():
            return {"parties": {"landlord": "L", "tenant": "T", "property": "P"},
                    "monthlyRent": "$1000", "leaseTerm": "12mo", "securityDeposit": "$1500"}
        from app.pdf_service import extract_pages
        word = extract_pages(str(FIX))[0].text.split()[0]
        return {"findings": [{"quoted_text": word, "page": 1, "category": "Deposit",
                              "severity": "illegal", "statute_id": "a",
                              "explanation": "e", "damages_estimate": 1500}]}
    def generate_text(self, prompt): return "<p>Dear Landlord</p>"

def setup_module(module):
    store = LocalVectorStore()
    store.seed([Statute(id="a", chapter="186", section="15B", title="Deposits",
                        text="deposit", embedding=[1.0, 0.0, 0.0])])
    state.vector_store = store
    state.llm = LLMService(FakeClient())
    state.embedder = FakeClient()
    state.seeded = True

def test_full_flow_upload_analyze_results():
    with TestClient(app) as client:
        with open(FIX, "rb") as f:
            up = client.post("/upload", files={"file": ("sample-lease.pdf", f, "application/pdf")})
        assert up.status_code == 200
        fid = up.json()["file_id"]
        assert "pii_redacted" in up.json()

        an = client.post("/analyze", json={"file_id": fid})
        assert an.status_code == 200

        st = client.get(f"/status/{fid}")
        assert st.status_code == 200 and st.json()["status"] in ("processing", "completed")

        doc = client.get(f"/document/{fid}")
        assert doc.status_code == 200
        body = doc.json()
        assert body["analysisSummary"]["issuesFound"] >= 1
        # The PII audit computed at upload is persisted onto the result.
        assert body["deidentificationSummary"]["redactedEntities"] == up.json()["pii_redacted"]
        # Once persisted, the job's in-memory payloads are evicted.
        assert fid not in state.redacted_pages and state.registry.get(fid) is None
        assert client.get(f"/status/{fid}").json()["status"] == "completed"

def test_pdf_endpoint_serves_bytes():
    with TestClient(app) as client:
        with open(FIX, "rb") as f:
            fid = client.post("/upload", files={"file": ("s.pdf", f, "application/pdf")}).json()["file_id"]
        r = client.get(f"/pdf/{fid}")
        assert r.status_code == 200 and r.content[:4] == b"%PDF"

def test_upload_rejects_non_pdf():
    with TestClient(app) as client:
        r = client.post("/upload", files={"file": ("doc.txt", b"hello", "text/plain")})
        assert r.status_code == 400


def test_upload_rejects_fake_pdf_by_magic_bytes():
    with TestClient(app) as client:
        r = client.post("/upload", files={"file": ("evil.pdf", b"MZ\x90 not a pdf", "application/pdf")})
        assert r.status_code == 400 and "valid PDF" in r.json()["detail"]


def test_upload_rejects_corrupt_pdf_cleanly():
    with TestClient(app) as client:
        r = client.post("/upload", files={"file": ("bad.pdf", b"%PDF-1.7\ngarbage", "application/pdf")})
        assert r.status_code == 400


def _pdf_bytes(text: str = "", password: str = "") -> bytes:
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    kwargs = {}
    if password:
        kwargs = {"encryption": fitz.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password}
    data = doc.tobytes(**kwargs)
    doc.close()
    return data


def test_upload_rejects_scanned_image_only_pdf():
    with TestClient(app) as client:
        r = client.post("/upload", files={"file": ("scan.pdf", _pdf_bytes(), "application/pdf")})
        assert r.status_code == 400 and "scanned" in r.json()["detail"]


def test_upload_rejects_password_protected_pdf():
    with TestClient(app) as client:
        data = _pdf_bytes("The tenant shall pay rent monthly. " * 5, password="secret")
        r = client.post("/upload", files={"file": ("locked.pdf", data, "application/pdf")})
        assert r.status_code == 400 and "password" in r.json()["detail"].lower()


def test_health_reports_backend_facts():
    with TestClient(app) as client:
        body = client.get("/health").json()
        assert body["status"] == "ok" and body["vector_backend"] == "local"
        assert body["statutes_loaded"] >= 1


def test_metadata_parties_are_restored_not_placeholders():
    """The LLM sees `[PERSON_1]`; the UI must get the real name back (server-side)."""
    class MetaClient(FakeClient):
        def generate_json(self, prompt, schema=None):
            if "metadata" in prompt.lower():
                import re
                tok = re.search(r"\[PERSON_\d+\]", prompt)
                return {"parties": {"landlord": tok.group(0) if tok else "",
                                    "tenant": "[PERSON_99]", "property": ""},
                        "monthlyRent": "$1000", "leaseTerm": "", "securityDeposit": "$1500"}
            return {"findings": []}
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "This lease is between landlord John Smith and the tenant.")
    page.insert_text((72, 100), "The tenant shall pay rent of $1000 each month to the landlord.")
    data = doc.tobytes(); doc.close()
    old = state.llm
    state.llm = LLMService(MetaClient())
    try:
        with TestClient(app) as client:
            fid = client.post("/upload", files={"file": ("l.pdf", data, "application/pdf")}).json()["file_id"]
            client.post("/analyze", json={"file_id": fid})
            md = client.get(f"/document/{fid}").json()["documentMetadata"]
    finally:
        state.llm = old
    assert "[" not in md["parties"]["landlord"] and "[" not in md["parties"]["tenant"]
    if md["parties"]["landlord"]:  # NER available → name restored
        assert "Smith" in md["parties"]["landlord"]

def test_status_unknown_id_returns_404():
    with TestClient(app) as client:
        r = client.get("/status/doesnotexist")
        assert r.status_code == 404

def test_report_returns_pdf():
    with TestClient(app) as client:
        with open(FIX, "rb") as f:
            fid = client.post("/upload", files={"file": ("s.pdf", f, "application/pdf")}).json()["file_id"]
        client.post("/analyze", json={"file_id": fid})
        client.get(f"/status/{fid}")  # flush background task
        r = client.get(f"/report/{fid}")
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"


def test_demand_letter_returns_pdf():
    with TestClient(app) as client:
        with open(FIX, "rb") as f:
            fid = client.post("/upload", files={"file": ("s.pdf", f, "application/pdf")}).json()["file_id"]
        client.post("/analyze", json={"file_id": fid})
        client.get(f"/status/{fid}")  # flush
        r = client.post("/demand-letter", json={"file_id": fid, "sender": {"name": "T"}, "recipient": {"name": "L"}})
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"


def test_demand_letter_requires_party_names():
    with TestClient(app) as client:
        with open(FIX, "rb") as f:
            fid = client.post("/upload", files={"file": ("s.pdf", f, "application/pdf")}).json()["file_id"]
        client.post("/analyze", json={"file_id": fid})
        r = client.post("/demand-letter", json={"file_id": fid, "sender": {"name": " "},
                                                "recipient": {"name": "L"}})
        assert r.status_code == 400 and "name" in r.json()["detail"]
