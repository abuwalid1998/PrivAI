"""Object storage. Content is encrypted before it leaves this process, so the
disk or the S3 bucket only ever holds ciphertext."""
from __future__ import annotations

import base64
import json
import uuid
from functools import lru_cache
from pathlib import Path

from cryptography.exceptions import InvalidTag

from ..core.config import get_settings
from ..vault import crypto
from ..vault.client import get_vault


class StorageError(Exception):
    pass


class FileStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def _path(self, ref: str) -> Path:
        tenant, _, name = ref.partition("/")
        return self.root / uuid.UUID(tenant).hex / uuid.UUID(name).hex  # parsing rejects path tricks

    def put(self, ref: str, blob: bytes) -> None:
        p = self._path(ref)
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(blob)

    def get(self, ref: str) -> bytes:
        return self._path(ref).read_bytes()

    def delete(self, ref: str) -> None:
        self._path(ref).unlink(missing_ok=True)


class S3Store:
    def __init__(self, cfg) -> None:
        import boto3
        from botocore.config import Config
        self.bucket = cfg.s3_bucket
        self.c = boto3.client("s3", endpoint_url=cfg.s3_endpoint or None, aws_access_key_id=cfg.s3_access_key,
                              aws_secret_access_key=cfg.s3_secret_key, region_name="us-east-1",
                              config=Config(connect_timeout=5, read_timeout=30, proxies={}, s3={"addressing_style": "path"}))
        try:
            self.c.head_bucket(Bucket=self.bucket)
        except Exception:
            self.c.create_bucket(Bucket=self.bucket)

    def put(self, ref, blob):
        self.c.put_object(Bucket=self.bucket, Key=ref, Body=blob)

    def get(self, ref):
        return self.c.get_object(Bucket=self.bucket, Key=ref)["Body"].read()

    def delete(self, ref):
        self.c.delete_object(Bucket=self.bucket, Key=ref)


@lru_cache
def backend():
    cfg = get_settings()
    return S3Store(cfg) if cfg.storage == "s3" else FileStore(cfg.data_dir / "objects")


def save(tenant: str, content: bytes) -> str:
    ref = f"{tenant}/{uuid.uuid4()}"
    dk = get_vault().new_data_key(tenant)
    sealed = crypto.seal(base64.b64decode(dk["key"]), content, crypto.aad("object", tenant, ref))
    head = json.dumps({"v": 1, "wrapped": dk["wrapped"], "kv": dk["version"]}).encode()
    try:
        backend().put(ref, len(head).to_bytes(4, "big") + head + sealed.nonce + sealed.tag + sealed.ciphertext)
    except Exception as exc:
        raise StorageError("object storage is unavailable") from exc
    return ref


def load(tenant: str, ref: str) -> bytes:
    if not ref.startswith(tenant + "/"):
        raise StorageError("object belongs to another tenant")
    try:
        blob = backend().get(ref)
    except Exception as exc:
        raise StorageError("the stored object is missing or storage is unavailable") from exc
    n = int.from_bytes(blob[:4], "big")
    head, rest = json.loads(blob[4:4 + n]), blob[4 + n:]
    key = base64.b64decode(get_vault().open_data_key(tenant, head["wrapped"], head["kv"]))
    try:
        return crypto.open_(key, crypto.Sealed(rest[:12], rest[28:], rest[12:28]), crypto.aad("object", tenant, ref))
    except InvalidTag as exc:
        raise StorageError("the stored object failed its integrity check") from exc


def delete(ref: str) -> None:
    backend().delete(ref)
