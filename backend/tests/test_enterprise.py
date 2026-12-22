"""Boundaries that only exist in the enterprise edition. Parts that need a real
server are skipped unless its address is given:
  PRIVAI_TEST_PG + PRIVAI_TEST_PG_OWNER, PRIVAI_TEST_TRANSIT=<addr>,<token>, PRIVAI_TEST_S3=<endpoint>"""
import json
import os
import types
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_vault import item

from app.ai_gateway.server import GatewaySettings, create_app as gateway_app
from app.core.config import Settings
from app.core.service_auth import sign
from app.database.session import open_session
from app.vault.kms import LocalKMS, TransitKMS
from app.vault.server import VaultSettings, create_app as vault_app
from app.vault.service import VaultError, VaultService

SECRET, OTHER = "s" * 40, "o" * 40
pg = pytest.mark.skipif(not os.environ.get("PRIVAI_TEST_PG"), reason="needs PostgreSQL")
transit = pytest.mark.skipif(not os.environ.get("PRIVAI_TEST_TRANSIT"), reason="needs a Transit KMS")
s3 = pytest.mark.skipif(not os.environ.get("PRIVAI_TEST_S3"), reason="needs an S3 endpoint")


@pytest.fixture
def vault_http(tmp_path):
    svc = VaultService(f"sqlite:///{tmp_path}/v.db", LocalKMS(tmp_path / "k.json"))
    return TestClient(vault_app(VaultSettings(client_secret=SECRET), svc))


def call(c, op, args, secret=SECRET, audience="privai-vault", path=None, body=None):
    raw = json.dumps(args).encode()
    return c.post(f"/v1/{op}", content=body or raw, headers={"x-privai-service": sign(secret, audience, path or f"/v1/{op}", raw)})


def test_vault_service_accepts_only_fresh_signed_requests(vault_http):
    args = {"tenant": "A", "items": [item()]}
    tok = call(vault_http, "tokenize", args).json()["result"]
    good = {"tenant": "A", "scopes": ["task:1"], "tokens": tok, "actor": "u"}
    assert call(vault_http, "detokenize", good).json()["result"] == {tok[0]: "Ahmad Khalil"}
    assert vault_http.post("/v1/detokenize", json=good).status_code == 401
    assert call(vault_http, "detokenize", good, secret=OTHER).status_code == 401
    assert call(vault_http, "detokenize", good, audience="privai-gateway").status_code == 401
    assert call(vault_http, "detokenize", good, path="/v1/tokenize").status_code == 401
    assert call(vault_http, "detokenize", good, body=json.dumps(good | {"tenant": "B"}).encode()).status_code == 401
    raw = json.dumps(good).encode()
    h = {"x-privai-service": sign(SECRET, "privai-vault", "/v1/detokenize", raw)}
    assert [vault_http.post("/v1/detokenize", content=raw, headers=h).status_code for _ in range(2)] == [200, 401]


def test_vault_service_exposes_only_listed_operations(vault_http):
    assert call(vault_http, "engine", {}).status_code == 404 and call(vault_http, "__init__", {}).status_code == 404


def test_gateway_service_checks_the_payload_itself():
    c = TestClient(gateway_app(GatewaySettings(client_secret=SECRET)))
    import hashlib
    from app.ai_gateway.gateway import canonical
    p = {"data": [{"x": "a.khalil@bank.ps"}], "instructions": ""}
    args = {"provider": "builtin", "payload": p, "payload_sha256": hashlib.sha256(canonical(p)).hexdigest(), "permitted": []}
    assert call(c, "generate", args, audience="privai-gateway").status_code == 403
    assert call(c, "generate", args).status_code == 401


def test_enterprise_refuses_to_start_with_weak_settings(tmp_path):
    with pytest.raises(RuntimeError) as e:
        Settings(edition="enterprise", data_dir=tmp_path, database_url="sqlite:///x", vault_mode="embedded", gateway_mode="embedded").finalize()
    for word in ("SESSION_SECRET", "PostgreSQL", "VAULT_MODE", "GATEWAY_MODE", "COOKIE_SECURE"):
        assert word in str(e.value)


@pg
def test_database_hides_other_institutions_even_without_a_where_clause(bank, fresh):
    bank.analyst.protect()
    fresh.analyst.protect()
    for tenant, want in ((bank.tid, {bank.tid}), (fresh.tid, {fresh.tid}), (None, set())):
        with open_session(tenant) as s:
            for table in ("assessments", "users", "audit_events", "policies"):
                assert {r[0] for r in s.execute(text(f"SELECT DISTINCT tenant_id FROM {table}"))} == want
    with open_session(bank.tid) as s:
        assert s.execute(text("UPDATE users SET status='DISABLED' WHERE tenant_id = :t"), {"t": fresh.tid}).rowcount == 0
        with pytest.raises(Exception, match="row-level security"):
            s.execute(text("UPDATE users SET tenant_id = :t"), {"t": fresh.tid})


@pg
def test_app_role_cannot_switch_the_protection_off(bank):
    for stmt in ("ALTER TABLE users DISABLE ROW LEVEL SECURITY", "DROP TRIGGER audit_append_only ON audit_events", "TRUNCATE audit_events", "DELETE FROM audit_events", "SET ROLE privai_owner"):
        with open_session(bank.tid) as s, pytest.raises(Exception, match="must be owner|permission denied"):
            s.execute(text(stmt))


@transit
def test_transit_kms(tmp_path):
    addr, token = os.environ["PRIVAI_TEST_TRANSIT"].split(",")
    t = uuid.uuid4().hex
    v = VaultService(f"sqlite:///{tmp_path}/v.db", TransitKMS(addr, token))
    assert v.healthy()
    tok = v.tokenize(t, [item()])
    d = [v.tokenize(t, [item(strategy="deterministic", scope="institution")])[0] for _ in range(2)]
    assert d[0] == d[1]
    old = v.new_data_key(t)
    assert v.rotate(t, "admin")["key_version"] == "2"
    v.revoke(t, "2", "admin")
    assert v.detokenize(t, ["task:1"], tok, "u") == {tok[0]: "Ahmad Khalil"}
    with pytest.raises(VaultError):
        v.open_data_key(t, old["wrapped"], old["version"])
    bad = VaultService(f"sqlite:///{tmp_path}/v.db", TransitKMS(addr, "wrong"))
    with pytest.raises(VaultError):
        bad.detokenize(t, ["task:1"], tok, "u")
    with pytest.raises(VaultError):
        VaultService(f"sqlite:///{tmp_path}/v.db", TransitKMS("http://127.0.0.1:1", token)).detokenize(t, ["task:1"], tok, "u")


@s3
def test_s3_holds_only_ciphertext(bank, monkeypatch):
    from app.artifacts import storage
    store = storage.S3Store(types.SimpleNamespace(s3_bucket="privai-test", s3_endpoint=os.environ["PRIVAI_TEST_S3"], s3_access_key="x", s3_secret_key="y"))
    monkeypatch.setattr(storage, "backend", lambda: store)
    ref = storage.save(str(bank.tid), b"confidential words")
    assert b"confidential" not in store.get(ref) and storage.load(str(bank.tid), ref) == b"confidential words"
    storage.delete(ref)
    with pytest.raises(storage.StorageError):
        storage.load(str(bank.tid), ref)


def test_scanned_image_is_read(bank):
    import io
    import shutil
    if not shutil.which("tesseract"):
        pytest.skip("needs Tesseract")
    from pathlib import Path
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1400, 260), "white")
    font = ImageFont.truetype(str(Path(__file__).parents[1] / "app/artifacts/fonts/DejaVuSans.ttf"), 40)
    ImageDraw.Draw(im).text((40, 60), "Customer Ahmad Khalil\nAccount number 123456789", fill="black", font=font)
    b = io.BytesIO()
    im.save(b, "PNG")
    t = bank.analyst.post("/tasks", files={"file": ("scan.png", b.getvalue())}).json()
    assert "Ahmad" not in json.dumps(t) and "123456789" not in json.dumps(t)
    assert {"PERSON", "ACCOUNT_NUMBER"} <= {f["entity_type"] for f in t["findings"]}
