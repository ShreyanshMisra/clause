"""Point persistence at a throwaway temp dir for the whole test session so
tests never touch the real data store."""
import os
import tempfile
import pytest

# Many tests register accounts from the same TestClient "IP"; lift the per-IP
# sign-up budget so the suite doesn't trip it (it's read at app import time).
os.environ.setdefault("REGISTER_MAX_PER_WINDOW", "10000")
import app.db as db


@pytest.fixture(scope="session", autouse=True)
def _temp_data_dir():
    tmp = tempfile.mkdtemp(prefix="clause-test-")
    db.init(tmp)
    yield
