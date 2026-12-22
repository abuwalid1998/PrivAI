"""Runs against the real application. By default: SQLite and the embedded vault.
With PRIVAI_TEST_PG / PRIVAI_TEST_PG_OWNER set: PostgreSQL with row-level security."""
import os
import tempfile
import time
import uuid

TMP = tempfile.mkdtemp(prefix="privai-test-")
os.environ.update(PRIVAI_DATA_DIR=TMP, PRIVAI_SEPARATION_OF_DUTIES="true", PRIVAI_BULK_DETOKENIZE_THRESHOLD="10",
                  PRIVAI_RATE_LIMIT_PER_MINUTE="100000", PRIVAI_LOGIN_ATTEMPTS_PER_MINUTE="1000", PRIVAI_ALLOWED_HOSTS="testserver,localhost")
if os.environ.get("PRIVAI_TEST_PG"):
    os.environ["PRIVAI_DATABASE_URL"] = os.environ["PRIVAI_TEST_PG"]
    os.environ["PRIVAI_OWNER_DATABASE_URL"] = os.environ["PRIVAI_TEST_PG_OWNER"]

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.ai_gateway.client import get_gateway  # noqa: E402
from app.ai_gateway.providers.base import AIProvider, ProviderError, Result  # noqa: E402
from app.api import work  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.permissions import ASSIGNABLE  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.database import bootstrap, session  # noqa: E402
from app.database.models import User  # noqa: E402
from app.main import app  # noqa: E402
from app.vault.service import make_engine  # noqa: E402

PW = "correct horse battery"
HASH = hash_password(PW)
BANK = [{"customer_name": "Ahmad Khalil", "account_number": "123456789", "balance": 4500, "country": "Palestine"},
        {"customer_name": "Sara Ahmad", "account_number": "987654321", "balance": 3200, "country": "Palestine"}]


class FakeAI(AIProvider):
    """Stands in for a model that can be told to misbehave."""

    def __init__(self):
        super().__init__({"id": "ollama", "label": "Fake model"})
        self.seen, self.reply, self.before_reply, self.error = [], lambda p: "# Report\n\nAll balances look normal.", None, None

    def models(self):
        return ["fake"]

    def generate(self, prompt, context, model_config):
        self.seen.append(prompt)
        if self.error:
            raise ProviderError(self.error)
        if self.before_reply:
            self.before_reply()
        return Result(self.reply(prompt), "fake")


class Actor:
    def __init__(self, code, email):
        self.c = TestClient(app, headers={"x-privai-csrf": "1"})
        r = self.c.post("/api/v1/auth/login", json={"institution": code, "email": email, "password": PW})
        assert r.status_code == 200, r.text

    def __getattr__(self, verb):
        return lambda path, **kw: getattr(self.c, verb)("/api/v1" + path, **kw)

    def protect(self, source=BANK, **kw):
        r = self.post("/tokenization/transform", json={"source": source, **kw})
        assert r.status_code == 200, r.text
        return r.json()

    def run(self, task, **kw):
        r = self.post("/ai/execute", json={"task_id": task, **kw})
        assert r.status_code == 202, r.text
        return self.wait(r.json()["id"])

    def wait(self, job):
        for _ in range(300):
            j = self.get(f"/ai/jobs/{job}").json()
            if j["status"] not in ("QUEUED", "RUNNING"):
                return j
            time.sleep(.05)
        raise AssertionError("job did not finish")


class Institution:
    def __init__(self):
        self.code = "T" + uuid.uuid4().hex[:8].upper()
        self.tid, _ = bootstrap.create_tenant(self.code, "Test bank", "admin@t.example", HASH, ["ADMIN"])
        for email, dept, roles in [("analyst", "Retail", ["ANALYST"]), ("analyst2", "Corporate", ["ANALYST"]), ("reviewer", "Compliance", ["REVIEWER"]),
                                   ("policy", "Compliance", ["POLICY_MANAGER"]), ("auditor", "Audit", ["AUDITOR"]),
                                   ("allroles", "Retail", [r for r in ASSIGNABLE])]:
            with session.open_session(self.tid) as s:
                u = User(id=uuid.uuid4(), tenant_id=self.tid, external_subject=email, email=f"{email}@t.example", department=dept, password_hash=HASH)
                s.add(u)
                s.flush()
                bootstrap.set_roles(s, u, roles)
                s.commit()

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        a = Actor(self.code, f"{name}@t.example")
        setattr(self, name, a)
        return a

    def publish(self, change):
        """Change the active policy the way people do: draft, submit, second person approves."""
        cur = self.policy.get("/policies/active").json()
        doc = cur["document"]
        change(doc)
        p = self.policy.post("/policies", json={"name": cur["name"], "document": doc}).json()
        assert self.policy.post(f"/policies/{p['id']}/submit").status_code == 200
        r = self.reviewer.post(f"/policies/{p['id']}/decide", json={"approve": True})
        assert r.status_code == 200, r.text
        return p


@pytest.fixture(scope="session", autouse=True)
def schema():
    cfg = get_settings()
    session.init_schema(make_engine(cfg.owner_database_url or cfg.db_url))


@pytest.fixture(scope="module")
def bank():
    return Institution()


@pytest.fixture
def fresh():
    return Institution()


@pytest.fixture
def ai():
    fake = FakeAI()
    gw = get_gateway()
    gw.providers["ollama"] = fake
    work._cache["at"] = 0
    work._cache["list"] = []
    return fake
