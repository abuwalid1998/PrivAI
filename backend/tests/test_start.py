"""The first-use checklist reports what really happened, per person and per role."""


def done(actor):
    return {x["id"]: x["done"] for x in actor.get("/start").json()["steps"]}


def test_checklist_follows_real_work(fresh, ai):
    a = fresh.analyst
    assert a.get("/start").json()["first_use"] is True
    assert done(a) == {"protect": False, "report": False, "download": False}
    task = a.protect()["job_id"]
    assert done(a) == {"protect": True, "report": False, "download": False}
    assert a.get("/start").json()["first_use"] is False
    job = a.run(task)
    assert done(a)["report"] is True
    r = a.post(f"/artifacts/{job['artifacts'][0]['id']}/finalize", json={"mode": "tokenized", "format": "csv", "entity_types": [], "reason": ""})
    assert r.status_code == 200, r.text
    assert all(done(a).values())
    # One person's work does not tick another person's boxes
    assert not any(done(fresh.analyst2).values())


def test_steps_match_the_role(fresh):
    assert set(done(fresh.auditor)) == set()
    assert set(done(fresh.policy)) == {"protect", "terms"}
    assert done(fresh.admin)["people"] is True and "protect" not in done(fresh.admin)
    fresh.policy.post("/dictionary", json={"term": "Falcon", "entity_type": "INSTITUTIONAL_TERM", "match": "value"})
    assert done(fresh.policy)["terms"] is True


def test_check_says_what_is_missing(fresh, ai, monkeypatch):
    from app.api import start
    state = {c["id"]: c for c in fresh.analyst.get("/start/check").json()["checks"]}
    assert state["detector"]["state"] == state["vault"]["state"] == state["policy"]["state"] == "ready"
    assert state["model"] == {"id": "model", "state": "ready", "detail": ["fake"]}
    monkeypatch.setattr(start.ner, "available", lambda: False)
    monkeypatch.setattr(start.shutil, "which", lambda _: None)
    state = {c["id"]: c["state"] for c in fresh.analyst.get("/start/check").json()["checks"]}
    assert state["detector"] == "problem" and state["scans"] == "optional"


def test_start_needs_sign_in():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.get("/api/v1/start").status_code == c.get("/api/v1/start/check").status_code == 401
