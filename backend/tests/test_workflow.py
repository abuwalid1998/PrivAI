import io
import json

import pytest
from conftest import BANK, PW, Actor
from fastapi.testclient import TestClient

from app.main import app


def test_banking_demo_end_to_end(bank):
    """Section 15: upload, discover, transform, assess, run, inspect, restore, audit."""
    from openpyxl import Workbook, load_workbook
    wb = Workbook()
    for row in (["Customer", "Account", "Balance", "Country", "Notes"], ["Ahmad Khalil", 123456789, 4500, "Palestine", "Ahmad Khalil asked for a new card"],
                ["Sara Ahmad", 987654321, 3200, "Palestine", "call +970 599 123 456"]):
        wb.active.append(row)
    b = io.BytesIO(); wb.save(b)
    t = bank.analyst.post("/tasks", files={"file": ("Ahmad Khalil.xlsx", b.getvalue())}, data={"purpose": "MONTHLY_REPORT", "instructions": "Compare Ahmad Khalil with the rest"}).json()
    assert t["status"] == "APPROVED", t
    assert {("Customer", "PERSON"), ("Account", "ACCOUNT_NUMBER"), ("Balance", "AMOUNT"), ("Country", "LOCATION")} <= {(f["field"], f["entity_type"]) for f in t["findings"]}
    assert t["residual_score"] < t["original_score"] and t["risk_reduction"] > 40
    blob = json.dumps(t, ensure_ascii=False)
    for secret in ("Ahmad Khalil", "Sara Ahmad", "123456789", "987654321", "599 123"):
        assert secret not in blob
    row = t["preview"][0]
    assert row["Balance"] == 4500 and row["Country"] == "Palestine" and row["Customer"].startswith("PERSON_") and row["Account"].startswith("ACCOUNT_")
    assert row["Customer"] in row["Notes"] and row["Customer"] in t["instructions"]  # the same person is the same token everywhere

    j = bank.analyst.run(t["id"])
    assert j["status"] == "COMPLETED" and j["artifacts"][0]["scan"] == "PASSED"
    art = j["artifacts"][0]["id"]
    rep = bank.analyst.get(f"/artifacts/{art}").json()["report"]
    assert row["Customer"] in rep and "7,700" in rep

    fin = lambda **kw: bank.analyst.post(f"/artifacts/{art}/finalize", json=kw)
    assert fin(mode="reidentified", format="html").status_code == 403  # no reason given
    f = fin(mode="reidentified", format="html", reason="Report for the branch manager", entity_types=["PERSON"]).json()
    html = bank.analyst.get(f"/artifacts/{f['id']}/download")
    assert "Ahmad Khalil" in html.text and html.headers["cache-control"] == "no-store"
    assert bank.allroles.get(f"/artifacts/{f['id']}/download").status_code == 403  # only its creator
    masked = fin(mode="masked", format="md", reason="Shared with a colleague").json()
    m = bank.analyst.get(f"/artifacts/{masked['id']}/download").text
    assert "A••• K•••" in m and "Ahmad Khalil" not in m
    x = fin(mode="reidentified", format="xlsx", reason="Working file for branch", entity_types=["PERSON"]).json()
    ws = load_workbook(io.BytesIO(bank.analyst.get(f"/artifacts/{x['id']}/download").content))["Data"]
    assert ws["A2"].value == "Ahmad Khalil" and ws["B2"].value.startswith("ACCOUNT_")  # account stays protected
    for fmt in ("pdf", "docx", "csv", "json"):
        d = fin(format=fmt).json()
        c = bank.analyst.get(f"/artifacts/{d['id']}/download").content
        assert len(c) > 50 and b"Ahmad" not in c


def test_the_ai_never_receives_raw_values(bank, ai):
    d = bank.analyst.protect([{"name": "Ahmad Khalil", "iban": "PS92PALS000000000400123456702", "balance": 10, "memo": "AHMAD KHALIL paid; ref a.k@bank.ps"}],
                             provider="ollama", instructions="Write about Ahmad Khalil, account 123456789")
    assert bank.analyst.run(d["job_id"])["status"] == "COMPLETED"
    assert len(ai.seen) == 1
    for secret in ("khalil", "PS92", "123456789", "a.k@bank.ps"):
        assert secret.lower() not in ai.seen[0].lower()


def test_gateway_refuses_raw_or_altered_payloads():
    import hashlib
    from app.ai_gateway.gateway import EgressRefused, Gateway, canonical
    g, raw = Gateway(), {"data": [{"x": "a.khalil@bank.ps"}], "instructions": ""}
    sha = hashlib.sha256(canonical(raw)).hexdigest()
    with pytest.raises(EgressRefused, match="unprotected"):
        g.generate("builtin", raw, sha, [])
    with pytest.raises(EgressRefused, match="assessed"):
        g.generate("builtin", {"data": [{"x": 1}], "instructions": ""}, sha, [])


def test_execute_has_no_way_to_send_raw_data(bank):
    d = bank.analyst.protect()
    r = bank.analyst.post("/ai/execute", json={"task_id": d["job_id"], "data": BANK})
    assert r.status_code == 422


def test_password_blocks_everything(bank):
    d = bank.analyst.protect([{"customer_name": "Ahmad Khalil", "note": "password: Winter2026!"}])
    assert d["status"] == "BLOCKED" and d["transformed_data"] is None and "Winter2026" not in json.dumps(d)
    assert bank.analyst.post("/ai/execute", json={"task_id": d["job_id"]}).status_code == 409


def test_idempotency_and_cancel(bank, ai):
    d = bank.analyst.protect(provider="ollama")
    h = {"idempotency-key": "k-1"}
    a, b = (bank.analyst.post("/ai/execute", json={"task_id": d["job_id"]}, headers=h).json()["id"] for _ in range(2))
    assert a == b
    bank.analyst.wait(a)
    import threading
    gate = threading.Event()
    ai.before_reply = lambda: gate.wait(5)
    j = bank.analyst.post("/ai/execute", json={"task_id": d["job_id"]}).json()["id"]
    assert bank.analyst.post(f"/ai/jobs/{j}/cancel").json()["status"] == "CANCELLED"
    gate.set()
    import time; time.sleep(.4)
    j = bank.analyst.get(f"/ai/jobs/{j}").json()
    assert j["status"] == "CANCELLED" and not j["artifacts"]


def test_model_failure_is_reported(bank, ai):
    d = bank.analyst.protect(provider="ollama")
    ai.error = "Ollama cannot be reached"
    j = bank.analyst.run(d["job_id"])
    assert j["status"] == "FAILED" and "cannot be reached" in j["error"]


def test_policy_lifecycle_and_validation(fresh):
    doc = fresh.policy.get("/policies/active").json()["document"]
    doc["rules"][0]["action"] = "NONSENSE"
    assert fresh.policy.post("/policies", json={"name": "Bad", "document": doc}).status_code == 422
    p = fresh.publish(lambda d: d["rules"].append({"id": "R100", "field": "balance", "action": "GENERALIZE", "generalize_to": "range"}))
    assert p["version"] == 2
    d = fresh.analyst.protect()
    assert d["policy_version"] == 2 and d["transformed_data"][0]["balance"] == "4000-4999"
    assert fresh.policy.post(f"/policies/{p['id']}/decide", json={"approve": True}).status_code == 403
    sim = fresh.policy.post("/policies/simulate", json={"source": BANK, "document": fresh.policy.get(f"/policies/{p['id']}").json()["document"]}).json()
    assert sim["result"][0]["balance"] == "4000-4999"


def test_policy_limits_who_may_restore(fresh):
    fresh.publish(lambda d: next(r for r in d["rules"] if r.get("entity_type") == "ACCOUNT_NUMBER").update(reidentify_roles=[]))
    d = fresh.analyst.protect()
    call = lambda f: fresh.analyst.post("/tokenization/detokenize", json={"task_id": d["job_id"], "tokens": [d["transformed_data"][0][f]], "reason": "monthly report"})
    assert call("customer_name").status_code == 200 and call("account_number").status_code == 403


def test_provider_not_in_policy_is_blocked(fresh, ai):
    fresh.publish(lambda d: d.update(allowed_providers=["builtin"]))
    assert fresh.analyst.protect(provider="ollama")["status"] == "BLOCKED"


def test_external_ai_always_needs_approval(fresh, ai):
    ai.external = True
    d = fresh.analyst.protect(provider="ollama")
    assert d["assessment"]["status"] == "REVIEW" and "outside the institution" in json.dumps(d["assessment"]["reasons"])


def test_dictionary_and_deterministic_tokens(fresh):
    fresh.policy.post("/dictionary", json={"term": "Project Falcon"})
    fresh.publish(lambda d: next(r for r in d["rules"] if r.get("entity_type") == "PERSON").update(token_strategy="deterministic", consistency="institution"))
    a, b = (fresh.analyst.protect([{"customer_name": "Ahmad Khalil", "about": "project falcon budget"}])["transformed_data"][0] for _ in range(2))
    assert a["customer_name"] == b["customer_name"] and a["about"].startswith("TERM_")


def test_sessions_csrf_and_roles(fresh):
    bank = fresh
    a = Actor(bank.code, "auditor@t.example")
    assert a.c.post("/api/v1/auth/logout", headers={"x-privai-csrf": ""}).status_code == 403
    cookie = dict(a.c.cookies)
    assert a.post("/auth/logout").status_code == 200
    c = TestClient(app, cookies=cookie)
    assert c.get("/api/v1/auth/me").status_code == 401  # a copied cookie dies with the session
    assert bank.analyst.get("/admin/users").status_code == 403 and bank.analyst.get("/audit/events").status_code == 403
    assert bank.admin.get("/tasks").status_code == 403 and bank.admin.post("/tokenization/transform", json={"source": BANK}).status_code == 403
    assert TestClient(app).post("/api/v1/auth/login", json={"institution": bank.code, "email": "analyst@t.example", "password": PW + "x"}).status_code == 401
    assert TestClient(app, base_url="http://evil.example").get("/api/v1/auth/config").status_code == 400
    r = bank.admin.post("/admin/users", json={"email": "x@t.example", "roles": ["ANALYST", "REVIEWER"], "password": PW})
    assert r.status_code == 422


def test_disabled_user_and_revoked_key_lose_access(fresh):
    a = fresh.analyst
    u = next(u for u in fresh.admin.get("/admin/users").json() if u["email"] == "analyst@t.example")
    fresh.admin.put(f"/admin/users/{u['id']}", json={"email": u["email"], "roles": u["roles"], "department": "Retail", "status": "DISABLED"})
    assert a.get("/auth/me").status_code == 401
    k = fresh.admin.post("/admin/api-keys", json={"name": "bot"}).json()
    h = {"authorization": "Bearer " + k["key"]}
    assert TestClient(app).get("/api/v1/auth/me", headers=h).json()["kind"] == "agent"
    fresh.admin.delete(f"/admin/api-keys/{k['id']}")
    assert TestClient(app).get("/api/v1/auth/me", headers=h).status_code == 401


def test_sql_source(bank, tmp_path, monkeypatch):
    import sqlite3
    db = sqlite3.connect(tmp_path / "core.db")
    db.execute("create table customers (customer_name text, account_number text, balance int)")
    db.execute("insert into customers values ('Ahmad Khalil', '123456789', 4500)")
    db.commit()
    monkeypatch.setenv("PRIVAI_SOURCE_CORE", f"sqlite:///{tmp_path}/core.db")
    sid = bank.admin.post("/sources", json={"name": "Core", "secret_name": "core", "relation": "customers", "departments": ["Retail"]}).json()["id"]
    t = bank.analyst.post("/tasks", data={"source_id": sid}).json()
    assert t["preview"][0]["customer_name"].startswith("PERSON_") and t["source"] == "Database table"
    assert bank.analyst2.post("/tasks", data={"source_id": sid}).status_code == 404
    assert bank.admin.post("/sources", json={"name": "Bad", "secret_name": "core", "relation": "x; drop table y"}).status_code == 422


def test_retention_deletes_data(fresh):
    from datetime import datetime, timezone
    from sqlalchemy import update
    from app.artifacts import storage
    from app.database.models import Assessment
    from app.database.session import open_session
    from app.workers.jobs import purge
    import uuid
    d = fresh.analyst.protect()
    with open_session(fresh.tid) as s:
        a = s.get(Assessment, uuid.UUID(d["job_id"]))
        ref = a.payload_ref
        a.expires_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
        s.commit()
    assert purge()["payloads"] >= 1
    with pytest.raises(storage.StorageError):
        storage.load(str(fresh.tid), ref)
    assert fresh.analyst.get(f"/tasks/{d['job_id']}").json()["status"] == "EXPIRED"


def test_stored_objects_are_encrypted_and_tamper_evident(bank):
    from app.artifacts import storage
    ref = storage.save(str(bank.tid), b"confidential words")
    p = storage.backend()._path(ref)
    raw = p.read_bytes()
    assert b"confidential" not in raw
    p.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    with pytest.raises(storage.StorageError, match="integrity"):
        storage.load(str(bank.tid), ref)
    with pytest.raises(storage.StorageError):
        storage.load(str(bank.tid), "11111111-1111-1111-1111-111111111111/" + ref.split("/")[1])


def test_upload_limit(bank):
    r = bank.analyst.post("/tasks", files={"file": ("x.txt", b"a" * (22 * 1024 * 1024))})
    assert r.status_code == 413


def test_dashboards(bank):
    d = bank.admin.get("/dashboards").json()
    assert d["security"]["tasks"] > 0 and d["governance"]["vault"]["total"] > 0 and d["ai"]["classifier_ready"]


def test_spreadsheet_formulas_are_neutralised(bank):
    d = bank.analyst.protect([{"customer_name": "Ahmad Khalil", "comment": "=HYPERLINK(1)", "balance": -5}, {"customer_name": "Sara Ahmad", "comment": "ok", "balance": 4}])
    j = bank.analyst.run(d["job_id"])
    f = bank.analyst.post(f"/artifacts/{j['artifacts'][0]['id']}/finalize", json={"format": "csv"}).json()
    text = bank.analyst.get(f"/artifacts/{f['id']}/download").text
    assert "'=HYPERLINK" in text and "'-5" not in text


def test_anomalous_volume_goes_to_review(fresh):
    for i in range(62):
        fresh.analyst.post("/tokenization/transform", json={"source": [{"balance": i}]})
    d = fresh.analyst.protect([{"balance": i} for i in range(3000)])
    assert d["assessment"]["status"] == "REVIEW" and "Unusual activity" in json.dumps(d["assessment"]["reasons"])


def test_a_date_inside_text_is_generalised(bank):
    d = bank.analyst.protect([{"customer_name": "Ahmad Khalil", "note": "Large deposit on 2026-03-12."}])
    assert d["transformed_data"][0]["note"] == "Large deposit on 2026-03."


def test_exported_cells_are_safe_and_empty_ones_stay_empty():
    from app.artifacts.render import _safe_cell
    assert _safe_cell("") == ""
    assert _safe_cell("Jordan") == "Jordan" and _safe_cell("-4,500.10") == "-4,500.10"
    assert _safe_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)" and _safe_cell("@SUM(1)") == "'@SUM(1)"
