"""Crash-safe, Git-ignored JSON record storage for whiskey extraction."""
from __future__ import annotations

import fcntl
import hashlib
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from bson.json_util import CANONICAL_JSON_OPTIONS, dumps, loads

DEFAULT_STORE = Path(__file__).resolve().parents[1] / 'data' / 'local_store'


def serialize(record: Any) -> bytes:
    return (dumps(record, json_options=CANONICAL_JSON_OPTIONS, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8')


class LocalStore:
    def __init__(self, root: str | Path = DEFAULT_STORE):
        self.root = Path(root).expanduser().resolve()
        self._lock = threading.RLock()

    def _path(self, collection: str, identifier: Any) -> Path:
        if not collection or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789_' for c in collection):
            raise ValueError('Invalid collection name')
        key = hashlib.sha256(serialize(identifier)).hexdigest()
        return self.root / collection / key[:2] / (key + '.json')

    def put(self, collection: str, record: dict) -> Path:
        if '_id' not in record:
            raise ValueError('Record must contain an _id')
        path = self._path(collection, record['_id'])
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(serialize(record)); stream.flush(); os.fsync(stream.fileno())
                os.replace(tmp, path)
                directory_fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            finally:
                if os.path.exists(tmp): os.unlink(tmp)
        return path

    def get(self, collection: str, identifier: Any) -> dict | None:
        path = self._path(collection, identifier)
        if not path.exists(): return None
        return loads(path.read_text(encoding='utf-8'))

    def delete(self, collection: str, identifier: Any) -> None:
        """Durably remove one record; callers must check its expected contents."""
        path = self._path(collection, identifier)
        with self._lock:
            if not path.exists(): return
            path.unlink()
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try: os.fsync(directory_fd)
            finally: os.close(directory_fd)

    def records(self, collection: str) -> Iterator[dict]:
        for path in sorted((self.root / collection).glob('*/*.json')):
            yield loads(path.read_text(encoding='utf-8'))

    @contextmanager
    def run_lock(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / '.lock').open('a+') as handle:
            try: fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc: raise RuntimeError('Local store is already in use') from exc
            try: yield
            finally: fcntl.flock(handle, fcntl.LOCK_UN)
