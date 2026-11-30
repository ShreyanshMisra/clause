from pathlib import Path
from fastapi.testclient import TestClient
import app.state as state
from app.main import app
from app.vector_store import LocalVectorStore, Statute
from app.llm_service import LLMService
from tests.test_api import FakeClient

FIX = Path(__file__).parent / "fixtures" / "sample-lease.pdf"
PW = "hunter2pass"
COOKIE = "clause_session"


def setup_module(module):
    store = LocalVectorStore()
    store.seed([Statute(id="a", chapter="186", section="15B", title="Deposits",
                        text="deposit", embedding=[1.0, 0.0, 0.0])])
    state.vector_store = store
    state.llm = LLMService(FakeClient())
    state.embedder = FakeClient()
    state.seeded = True


def _auth(client, email, password=PW):
    """Register (or log in) and return an Authorization header carrying the session
    token. The cookie jar is cleared so each request's identity is explicit."""
    r = client.post("/register", json={"email": email, "password": password})
    if r.status_code == 409:
        r = client.post("/login", json={"email": email, "password": password})
    token = r.cookies.get(COOKIE)
    client.cookies.clear()
    assert token
    return {"Authorization": f"Bearer {token}"}


def test_register_rejects_bad_email_and_short_password():
    with TestClient(app) as client:
        assert client.post("/register", json={"email": "nope", "password": PW}).status_code == 400
        assert client.post("/register", json={"email": "a@example.com",
                                              "password": "short"}).status_code == 400


def test_register_sets_httponly_session_cookie():
    with TestClient(app) as client:
        r = client.post("/register", json={"email": "  User@Example.COM ", "password": PW})
        assert r.status_code == 200
        assert r.json() == {"email": "user@example.com"}  # token never in the body
        set_cookie = r.headers["set-cookie"]
        assert COOKIE in set_cookie and "HttpOnly" in set_cookie
        assert "samesite=lax" in set_cookie.lower()
        # The cookie alone authenticates (survives a page reload).
        assert client.get("/me").json() == {"email": "user@example.com"}
        assert client.get("/cases").status_code == 200


def test_register_rejects_existing_email():
    with TestClient(app) as client:
        client.post("/register", json={"email": "dupe@example.com", "password": PW})
        r = client.post("/register", json={"email": "dupe@example.com", "password": PW})
        assert r.status_code == 409


def test_login_unknown_email_does_not_create_account():
    with TestClient(app) as client:
        r = client.post("/login", json={"email": "typo@example.com", "password": PW})
        assert r.status_code == 401
        assert client.post("/login", json={"email": "typo@example.com",
                                           "password": PW}).status_code == 401


def test_login_wrong_password_rejected():
    with TestClient(app) as client:
        client.post("/register", json={"email": "pw@example.com", "password": PW})
        client.cookies.clear()
        r = client.post("/login", json={"email": "pw@example.com", "password": "wrongpass1"})
        assert r.status_code == 401
        ok = client.post("/login", json={"email": "pw@example.com", "password": PW})
        assert ok.status_code == 200 and ok.cookies.get(COOKIE)


def test_logout_clears_session():
    with TestClient(app) as client:
        client.post("/register", json={"email": "bye@example.com", "password": PW})
        assert client.get("/me").json()["email"] == "bye@example.com"
        client.post("/logout")
        assert client.get("/me").json()["email"] is None


def test_login_locks_out_after_repeated_bad_passwords():
    with TestClient(app) as client:
        email = "lockme@example.com"
        client.post("/register", json={"email": email, "password": PW})
        # Five wrong passwords are rejected as 401; the sixth is throttled.
        for _ in range(5):
            r = client.post("/login", json={"email": email, "password": "wrongpass1"})
            assert r.status_code == 401
        blocked = client.post("/login", json={"email": email, "password": "wrongpass1"})
        assert blocked.status_code == 429
        assert blocked.headers.get("Retry-After")


def test_cases_requires_valid_token():
    with TestClient(app) as client:
        assert client.get("/cases").status_code == 401
        assert client.get("/cases", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_uploaded_case_appears_in_user_dashboard():
    email = "tenant@example.com"
    with TestClient(app) as client:
        hdr = _auth(client, email)
        with open(FIX, "rb") as f:
            up = client.post("/upload", headers=hdr,
                             files={"file": ("lease.pdf", f, "application/pdf")})
        fid = up.json()["file_id"]
        client.post("/analyze", headers=hdr, json={"file_id": fid})

        cases = client.get("/cases", headers=hdr).json()["cases"]
        case = next(c for c in cases if c["id"] == fid)
        assert case["status"] == "completed"
        assert case["issues_found"] >= 1


def test_case_isolated_between_users():
    with TestClient(app) as client:
        a, b = _auth(client, "a@example.com"), _auth(client, "b@example.com")
        with open(FIX, "rb") as f:
            fid = client.post("/upload", headers=a,
                              files={"file": ("l.pdf", f, "application/pdf")}).json()["file_id"]
        other = client.get("/cases", headers=b).json()["cases"]
        assert fid not in [c["id"] for c in other]


def test_owned_case_endpoints_reject_other_users():
    with TestClient(app) as client:
        owner = _auth(client, "owner@example.com")
        attacker = _auth(client, "attacker@example.com")
        with open(FIX, "rb") as f:
            fid = client.post("/upload", headers=owner,
                              files={"file": ("l.pdf", f, "application/pdf")}).json()["file_id"]
        client.post("/analyze", headers=owner, json={"file_id": fid})

        # Owner can read their own case + PDF.
        assert client.get(f"/document/{fid}", headers=owner).status_code == 200
        assert client.get(f"/pdf/{fid}", headers=owner).status_code == 200

        # Another user — and an unauthenticated request — get 404 (not 403), so
        # we never confirm the file_id exists.
        for hdr in (attacker, {}):
            assert client.get(f"/document/{fid}", headers=hdr).status_code == 404
            assert client.get(f"/pdf/{fid}", headers=hdr).status_code == 404
            assert client.get(f"/status/{fid}", headers=hdr).status_code == 404
            assert client.post("/demand-letter", headers=hdr,
                               json={"file_id": fid}).status_code == 404
            # Expensive, owner-scoped mutations are equally off-limits (IDOR guard).
            assert client.post("/analyze", headers=hdr,
                               json={"file_id": fid}).status_code == 404
            assert client.delete(f"/cases/{fid}", headers=hdr).status_code == 404
            assert client.get(f"/report/{fid}", headers=hdr).status_code == 404


def test_guest_case_remains_public():
    # A case uploaded with no account (owner is NULL) stays accessible — this is
    # the demo/anonymous path the base test suite relies on.
    with TestClient(app) as client:
        with open(FIX, "rb") as f:
            fid = client.post("/upload",
                              files={"file": ("l.pdf", f, "application/pdf")}).json()["file_id"]
        assert client.get(f"/pdf/{fid}").status_code == 200


def test_owner_can_delete_case_and_pdf():
    import os
    with TestClient(app) as client:
        hdr = _auth(client, "deleter@example.com")
        with open(FIX, "rb") as f:
            fid = client.post("/upload", headers=hdr,
                              files={"file": ("l.pdf", f, "application/pdf")}).json()["file_id"]
        client.post("/analyze", headers=hdr, json={"file_id": fid})
        assert os.path.exists(state.pdf_path(fid))
        assert client.delete(f"/cases/{fid}", headers=hdr).status_code == 200
        assert not os.path.exists(state.pdf_path(fid))
        assert client.get(f"/document/{fid}", headers=hdr).status_code == 404
        assert fid not in [c["id"] for c in client.get("/cases", headers=hdr).json()["cases"]]


def test_rate_limit_uses_forwarded_client_ip():
    from app.main import _client_ip
    class Req:
        def __init__(self, headers, host="10.0.0.1"):
            self.headers = headers
            self.client = type("C", (), {"host": host})()
    assert _client_ip(Req({"x-forwarded-for": "203.0.113.9, 10.0.0.1"})) == "203.0.113.9"
    assert _client_ip(Req({})) == "10.0.0.1"
