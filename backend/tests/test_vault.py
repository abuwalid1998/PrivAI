from datetime import datetime, timedelta, timezone

import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy import select, update

from app.vault import crypto
from app.vault.kms import LocalKMS
from app.vault.service import VaultError, VaultService
from app.vault.store import TokenMapping, VaultAccess


@pytest.fixture
def vault(tmp_path):
    return VaultService(f"sqlite:///{tmp_path}/v.db", LocalKMS(tmp_path / "keys.json"))


def item(v="Ahmad Khalil", t="PERSON", scope="task:1", strategy="random", **kw):
    return {"value": v, "entity_type": t, "prefix": t, "scope_id": scope, "strategy": strategy, **kw}


def test_round_trip_and_no_plaintext_at_rest(vault, tmp_path):
    tok = vault.tokenize("A", [item(), item("123456789", "ACCOUNT")])
    assert vault.detokenize("A", ["task:1"], tok, "u") == {tok[0]: "Ahmad Khalil", tok[1]: "123456789"}
    vault.engine.dispose()
    raw = b"".join(p.read_bytes() for p in tmp_path.iterdir())
    assert b"Ahmad" not in raw and b"123456789" not in raw


def test_nonces_are_unique(vault):
    vault.tokenize("A", [item(f"name {i}") for i in range(500)])
    with vault.sessions() as s:
        n = s.scalars(select(TokenMapping.nonce)).all()
    assert len(set(n)) == 500


def test_strategies(vault):
    r1, r2 = vault.tokenize("A", [item()]), vault.tokenize("A", [item()])
    assert r1 != r2  # random: unlinkable across calls
    a, b = vault.tokenize("A", [item(), item()])
    assert a == b  # ...but consistent within one
    s = [vault.tokenize("A", [item(strategy="session", scope=x)])[0] for x in ("task:7", "task:7", "task:8")]
    assert s[0] == s[1] != s[2]
    d = [vault.tokenize(t, [item(strategy="deterministic", scope="institution")])[0] for t in ("A", "A", "B")]
    assert d[0] == d[1] != d[2]  # each institution has its own HMAC key


def test_other_tenant_and_other_scope_resolve_nothing(vault):
    tok = vault.tokenize("A", [item()])
    assert vault.detokenize("B", ["task:1"], tok, "u") == {}
    assert vault.detokenize("A", ["task:2"], tok, "u") == {}


def test_expired_token_is_gone_and_purged(vault):
    past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    tok = vault.tokenize("A", [item(expires_at=past)])
    assert vault.detokenize("A", ["task:1"], tok, "u") == {}
    assert vault.purge("A") == 1


@pytest.mark.parametrize("change", [{"ciphertext": b"\0" * 12}, {"tenant_id": "B"}, {"token": "PERSON_00000000"}, {"scope_id": "task:2"}, {"entity_type": "EMAIL"}])
def test_tampering_or_moving_a_record_is_detected(vault, change):
    """The ciphertext is bound to its tenant, token, scope and type."""
    tok = vault.tokenize("A", [item()])[0]
    with vault.sessions.begin() as s:
        s.execute(update(TokenMapping).values(**change))
    with pytest.raises(VaultError):
        vault.detokenize(change.get("tenant_id", "A"), [change.get("scope_id", "task:1")], [change.get("token", tok)], "u")
    with vault.sessions() as s:
        assert s.scalars(select(VaultAccess.outcome)).all()[-1] == "FAILED"


def test_rotation_keeps_values_readable_and_revocation_destroys_old_keys(vault):
    tok = vault.tokenize("A", [item()])
    old = vault.new_data_key("A")
    assert vault.rotate("A", "admin") == {"key_version": "2", "rewrapped": 1}
    assert vault.stats("A")["key_versions"] == ["2"]
    assert vault.detokenize("A", ["task:1"], tok, "u") == {tok[0]: "Ahmad Khalil"}
    assert vault.open_data_key("A", old["wrapped"], old["version"]) == old["key"]
    vault.revoke("A", "2", "admin")
    assert vault.detokenize("A", ["task:1"], tok, "u") == {tok[0]: "Ahmad Khalil"}
    with pytest.raises(VaultError):
        vault.open_data_key("A", old["wrapped"], old["version"])


def test_leak_check_names_tokens_not_values(vault):
    tok = vault.tokenize("A", [item("1234 5678", "ACCOUNT")])
    assert vault.leaked("A", ["task:1"], tok, "see account 1234-5678.", "u") == tok
    assert vault.leaked("A", ["task:1"], tok, "nothing here", "u") == []


def test_wrong_aad_fails():
    k = crypto.new_dek()
    with pytest.raises(InvalidTag):
        crypto.open_(k, crypto.seal(k, b"x", crypto.aad("a", "bc")), crypto.aad("ab", "c"))


def test_parallel_deterministic_requests_agree(vault):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(lambda _: vault.tokenize("A", [item(strategy="deterministic", scope="institution")])[0], range(24)))
    assert len(set(got)) == 1
