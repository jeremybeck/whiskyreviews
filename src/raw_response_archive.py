"""Durable local archive of raw provider responses, separate from MongoDB."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_ARCHIVE = Path(__file__).resolve().parents[1] / "data" / "raw_response_archive"


def archive_root() -> Path:
    return Path(os.environ.get("WHISKEY_RAW_ARCHIVE_DIR", str(DEFAULT_ARCHIVE))).expanduser().resolve()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def write_response(post_id: str, body: dict, receipt: dict | None = None) -> dict:
    if not re.fullmatch(r"[a-f0-9]{64}", post_id):
        raise ValueError("Invalid post extraction ID")
    checksum = hashlib.sha256(_canonical(body)).hexdigest()
    relative = f"{post_id[:2]}/{post_id}--{checksum}.json.gz"
    destination = archive_root() / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    reference = {"path": relative, "sha256": checksum, "format": "json-gzip-v1"}
    if destination.exists():
        load_response(reference)
        return reference
    envelope = {"archive_version": 1, "post_extraction_id": post_id, "body_sha256": checksum,
                "body": body, "receipt": receipt}
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            with gzip.GzipFile(fileobj=handle, mode="wb", mtime=0) as compressed:
                compressed.write(_canonical(envelope))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    load_response(reference)
    return reference


def load_response(reference: dict) -> dict:
    if reference.get("format") != "json-gzip-v1":
        raise ValueError("Unsupported raw response archive format")
    root = archive_root()
    path = (root / reference["path"]).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Archive path is outside the archive directory")
    with gzip.open(path, "rb") as handle:
        envelope = json.load(handle)
    actual = hashlib.sha256(_canonical(envelope["body"])).hexdigest()
    if actual != reference.get("sha256") or actual != envelope.get("body_sha256"):
        raise ValueError(f"Raw response archive checksum mismatch: {path}")
    return envelope


def find_orphan(post_id: str) -> tuple[dict, dict] | None:
    if not re.fullmatch(r"[a-f0-9]{64}", post_id):
        raise ValueError("Invalid post extraction ID")
    matches = list((archive_root() / post_id[:2]).glob(f"{post_id}--*.json.gz"))
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError(f"Multiple unlinked raw responses for {post_id}; inspect the local archive")
    name = matches[0].name
    checksum = name.removeprefix(post_id + "--").removesuffix(".json.gz")
    ref = {"path": f"{post_id[:2]}/{name}", "sha256": checksum, "format": "json-gzip-v1"}
    return ref, load_response(ref)
