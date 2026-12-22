"""Token vault: tokenise, resolve, issue data keys, rotate, revoke, purge."""
from __future__ import annotations

import base64
import logging
import secrets
from datetime import datetime, timezone

from cryptography.exceptions import InvalidTag
from sqlalchemy import create_engine, delete, event, func, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from . import crypto
from .kms import KMS, KMSError
from .store import TokenMapping, VaultAccess, VaultBase

log = logging.getLogger("privai.vault")
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O, U
TOKEN_LEN = 8


class VaultError(Exception):
    """Any failure to protect or resolve. Callers must treat it as 'deny'."""


def _body(raw: bytes, length: int) -> str:
    n = int.from_bytes(raw, "big")
    out = []
    for _ in range(length):
        n, r = divmod(n, 32)
        out.append(ALPHABET[r])
    return "".join(out)


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30}, hide_parameters=True)

        @event.listens_for(eng, "connect")
        def _pragmas(conn, _):
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA secure_delete=ON")
        return eng
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)  # errors must not print stored values


def _utc(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


class VaultService:
    def __init__(self, url: str, kms: KMS, create: bool = True) -> None:
        self.engine = make_engine(url)
        self.kms = kms
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        if create:
            VaultBase.metadata.create_all(self.engine)

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _aad(tenant: str, token: str, scope: str, etype: str) -> bytes:
        return crypto.aad("token", tenant, token, scope, etype)

    def _access(self, s: Session, tenant: str, op: str, actor: str, scopes: str, count: int, outcome: str) -> None:
        s.add(VaultAccess(tenant_id=tenant, operation=op, actor=actor[:100], scope_id=scopes, count=count, outcome=outcome))

    def _decrypt(self, m: TokenMapping, deks: dict) -> str:
        key = (m.wrapped_dek, m.key_version)
        if key not in deks:
            deks[key] = self.kms.unwrap(m.tenant_id, m.wrapped_dek, m.key_version)
        sealed = crypto.Sealed(m.nonce, m.ciphertext, m.auth_tag)
        return crypto.open_(deks[key], sealed, self._aad(m.tenant_id, m.token, m.scope_id, m.entity_type)).decode()

    def _live(self, tenant: str, scopes: list[str], tokens: list[str]):
        return select(TokenMapping).where(
            TokenMapping.tenant_id == tenant, TokenMapping.scope_id.in_(scopes), TokenMapping.token.in_(tokens),
            or_(TokenMapping.expires_at.is_(None), TokenMapping.expires_at > datetime.now(timezone.utc)))

    # -- operations --------------------------------------------------------
    def tokenize(self, tenant: str, items: list[dict]) -> list[str]:
        """items: {value, entity_type, scope_id, strategy: random|session|deterministic,
                 prefix?, expires_at?}

        Equal (value, type, scope, strategy) items in one call share a token."""
        if not items:
            return []
        for attempt in range(4):
            try:
                return self._tokenize(tenant, items)
            except KMSError as exc:
                raise VaultError(str(exc)) from exc
            except IntegrityError:
                continue  # another request stored the same value first; reuse its token
        raise VaultError("too much contention on this scope")

    def _tokenize(self, tenant: str, items: list[dict]) -> list[str]:
        keys = [(i["scope_id"], i["entity_type"], i["strategy"], i["value"]) for i in items]
        first = {k: i for k, i in reversed(list(zip(keys, items)))}
        uniq = list(first)
        digests = self.kms.hmac_many(tenant, [crypto.aad(k[0], k[1], k[3]) for k in uniq])
        dek = crypto.new_dek()
        wrapped, version = self.kms.wrap(tenant, dek)
        result: dict[tuple, str] = {}
        with self.sessions.begin() as s:
            linkable = {k: d.hex() for k, d in zip(uniq, digests) if k[2] != "random"}
            existing: dict[tuple, TokenMapping] = {}
            fps = list(linkable.values())
            for i in range(0, len(fps), 500):
                for m in s.scalars(select(TokenMapping).where(TokenMapping.tenant_id == tenant,
                                                              TokenMapping.fingerprint.in_(fps[i:i + 500]))):
                    exp = _utc(m.expires_at)
                    if exp and exp <= datetime.now(timezone.utc):
                        s.delete(m)
                    else:
                        existing[(m.scope_id, m.entity_type, m.fingerprint)] = m
            s.flush()
            for k, digest in zip(uniq, digests):
                scope, etype, strategy, value = k
                item = first[k]
                hit = existing.get((scope, etype, linkable.get(k)))
                if hit:
                    result[k] = hit.token
                    # keep the longest lifetime that was asked for
                    want = _parse(item.get("expires_at"))
                    if hit.expires_at and (want is None or want > _utc(hit.expires_at)):
                        hit.expires_at = want
                    continue
                token = self._new_token(s, tenant, item.get("prefix") or etype, strategy, digest)
                sealed = crypto.seal(dek, value.encode(), self._aad(tenant, token, scope, etype))
                s.add(TokenMapping(
                    tenant_id=tenant, token=token, entity_type=etype, scope_id=scope, fingerprint=linkable.get(k),
                    ciphertext=sealed.ciphertext, nonce=sealed.nonce, auth_tag=sealed.tag,
                    wrapped_dek=wrapped, key_version=version, expires_at=_parse(item.get("expires_at"))))
                result[k] = token
        return [result[k] for k in keys]

    def _new_token(self, s: Session, tenant: str, prefix: str, strategy: str, digest: bytes) -> str:
        for attempt in range(8):
            if strategy == "deterministic":
                body = _body(digest, TOKEN_LEN + attempt)  # a longer body resolves a collision
            else:
                body = "".join(secrets.choice(ALPHABET) for _ in range(TOKEN_LEN))
            token = f"{prefix}_{body}"
            with s.no_autoflush:
                taken = s.scalar(select(func.count()).select_from(TokenMapping).where(
                    TokenMapping.tenant_id == tenant, TokenMapping.token == token))
            if not taken and not any(isinstance(o, TokenMapping) and o.token == token for o in s.new):
                return token
        raise VaultError("could not allocate a token")

    def detokenize(self, tenant: str, scopes: list[str], tokens: list[str], actor: str) -> dict[str, str]:
        """Returns only what resolves. Foreign, expired or unknown tokens are absent."""
        out: dict[str, str] = {}
        deks: dict = {}
        with self.sessions.begin() as s:
            try:
                for i in range(0, len(tokens), 500):
                    for m in s.scalars(self._live(tenant, scopes, tokens[i:i + 500])):
                        out[m.token] = self._decrypt(m, deks)
            except (InvalidTag, KMSError) as exc:
                self._access(s, tenant, "detokenize", actor, ",".join(scopes), len(tokens), "FAILED")
                s.commit()
                raise VaultError("vault record failed authentication or its key is unavailable") from exc
            self._access(s, tenant, "detokenize", actor, ",".join(scopes), len(tokens),
                         "OK" if len(out) == len(set(tokens)) else "PARTIAL" if out else "DENIED")
        return out

    def leaked(self, tenant: str, scopes: list[str], tokens: list[str], text: str, actor: str) -> list[str]:
        """Which of these tokens' original values appear in ``text``? Only token
        names are returned, so the caller learns nothing it did not already hold."""
        hay = _squash(text)
        hits, deks = [], {}
        try:
            with self.sessions.begin() as s:
                for i in range(0, len(tokens), 500):
                    for m in s.scalars(self._live(tenant, scopes, tokens[i:i + 500])):
                        needle = _squash(self._decrypt(m, deks))
                        if len(needle) >= 4 and needle in hay:
                            hits.append(m.token)
                self._access(s, tenant, "leak-check", actor, ",".join(scopes), len(tokens), "OK")
        except (InvalidTag, KMSError) as exc:
            raise VaultError("leak check failed") from exc
        return hits

    # Data keys for encrypting payloads and artifacts outside the vault
    def new_data_key(self, tenant: str) -> dict:
        dek = crypto.new_dek()
        try:
            wrapped, version = self.kms.wrap(tenant, dek)
        except KMSError as exc:
            raise VaultError(str(exc)) from exc
        return {"key": base64.b64encode(dek).decode(), "wrapped": base64.b64encode(wrapped).decode(), "version": version}

    def open_data_key(self, tenant: str, wrapped: str, version: str) -> str:
        try:
            return base64.b64encode(self.kms.unwrap(tenant, base64.b64decode(wrapped), version)).decode()
        except (KMSError, InvalidTag) as exc:
            raise VaultError("data key unavailable") from exc

    def rotate(self, tenant: str, actor: str) -> dict:
        """New KEK version, then re-wrap every DEK. Values are not re-encrypted.

        Artifact data keys keep their old version, so old KEKs stay usable for
        them until ``revoke`` is called explicitly."""
        try:
            version = self.kms.rotate(tenant)
            rewrapped: dict = {}
            count = 0
            with self.sessions.begin() as s:
                for m in s.scalars(select(TokenMapping).where(TokenMapping.tenant_id == tenant)):
                    key = (m.wrapped_dek, m.key_version)
                    if key not in rewrapped:
                        rewrapped[key] = self.kms.wrap(tenant, self.kms.unwrap(tenant, m.wrapped_dek, m.key_version))
                    m.wrapped_dek, m.key_version = rewrapped[key]
                    count += 1
                self._access(s, tenant, "rotate", actor, "*", count, "OK")
        except (KMSError, InvalidTag) as exc:
            raise VaultError("key rotation failed; previous keys remain valid") from exc
        return {"key_version": version, "rewrapped": count}

    def revoke(self, tenant: str, below_version: str, actor: str) -> None:
        try:
            self.kms.revoke_below(tenant, below_version)
        except KMSError as exc:
            raise VaultError(str(exc)) from exc
        with self.sessions.begin() as s:
            self._access(s, tenant, "revoke", actor, "*", 0, f"BELOW_{below_version}")

    def purge(self, tenant: str) -> int:
        with self.sessions.begin() as s:
            return s.execute(delete(TokenMapping).where(
                TokenMapping.tenant_id == tenant, TokenMapping.expires_at.is_not(None),
                TokenMapping.expires_at <= datetime.now(timezone.utc))).rowcount

    def stats(self, tenant: str) -> dict:
        with self.sessions() as s:
            rows = s.execute(select(TokenMapping.entity_type, func.count()).where(
                TokenMapping.tenant_id == tenant).group_by(TokenMapping.entity_type)).all()
            versions = s.scalars(select(TokenMapping.key_version).where(TokenMapping.tenant_id == tenant).distinct()).all()
        return {"by_entity": {k: v for k, v in rows}, "total": sum(v for _, v in rows), "key_versions": sorted(versions)}

    def healthy(self) -> bool:
        try:
            with self.sessions() as s:
                s.execute(select(1))
            return self.kms.healthy()
        except Exception:
            return False


def _parse(v) -> datetime | None:
    if v is None or isinstance(v, datetime):
        return v
    return datetime.fromisoformat(v)


def _squash(text: str) -> str:
    """Compare ignoring case, spaces and separators, so '1234-5678' matches '12345678'."""
    return "".join(c for c in text.casefold() if c.isalnum())
