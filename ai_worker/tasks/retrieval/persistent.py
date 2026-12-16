"""Durable, local Key-only vector cache with atomic build publication.

No raw text, query, health record or source paragraph is written to this database.
The namespace is an explicit trusted configuration (mock and live must differ).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .core import Embedder, Index, Record, SearchError, cache_key, parse_date, unit_vector

SCHEMA_VERSION = 1
NORMALIZER_VERSION = "nfc-casefold-v1"


def _json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _namespace(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 100 or value != value.strip():
        raise SearchError("invalid cache namespace")
    return value


@dataclass(frozen=True)
class BuildResult:
    index: Index
    snapshot_id: str
    cache_hits: int
    cache_misses: int


class PersistentCache:
    """SQLite transactions prevent partial publication; never holds a lock over API calls.

    Concurrent cold builds can repeat calls, but cannot publish partial vector sets.
    Use distinct namespace values for provider/deployment revisions and mock/live.
    """

    def __init__(self, path: str | Path, *, namespace: str):
        self.path = Path(path)
        self.namespace = _namespace(namespace)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise SearchError("unsupported cache schema")
            if version == 0:
                # Never adopt an unrelated database with unversioned tables.
                if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
                    raise SearchError("unexpected unversioned database")
                conn.execute(
                    "CREATE TABLE vectors (namespace TEXT NOT NULL, key_hash TEXT NOT NULL, model TEXT NOT NULL, dimensions INTEGER NOT NULL, payload TEXT NOT NULL, checksum TEXT NOT NULL, PRIMARY KEY(namespace,key_hash))"
                )
                conn.execute(
                    "CREATE TABLE snapshots (namespace TEXT NOT NULL, snapshot_id TEXT NOT NULL, manifest TEXT NOT NULL, PRIMARY KEY(namespace,snapshot_id))"
                )
                conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def _connect(self):
        # sqlite Connection context managers do not close connections by themselves.
        return _Connection(self.path)

    def _load(self, hashes: set[str], model: str, dimensions: int) -> dict:
        result = {}
        with self._connect() as conn:
            for key_hash in sorted(hashes):
                row = conn.execute(
                    "SELECT model, dimensions, payload, checksum FROM vectors WHERE namespace=? AND key_hash=?",
                    (self.namespace, key_hash),
                ).fetchone()
                if row is None:
                    continue
                m, d, payload, checksum = row
                if (m, d) != (model, dimensions) or _hash(payload) != checksum:
                    raise SearchError("cache integrity failure")
                try:
                    raw = json.loads(payload)
                    if not isinstance(raw, list):
                        raise SearchError("invalid vector payload")
                    result[key_hash] = unit_vector(raw, dimensions)
                except (ValueError, TypeError, OverflowError) as exc:
                    raise SearchError("cache integrity failure") from exc
        return result

    def build(self, records: Iterable[Record], provider: Embedder, *, as_of: date) -> BuildResult:
        if type(as_of) is not date:
            raise SearchError("invalid as_of")
        records = tuple(records)
        if len({r.paragraph_id for r in records}) != len(records):
            raise SearchError("duplicate paragraph ID")
        eligible = tuple(r for r in records if r.eligible(as_of))
        for r in eligible:
            dates = [parse_date(r.metadata[k], nullable=True) for k in ("published_at", "updated_at", "retrieved_at")]
            known = [d for d in dates if d is not None]
            if known != sorted(known):
                raise SearchError("inconsistent source dates")
        model, dim = provider.model, provider.dimensions
        if not isinstance(model, str) or not model.strip() or type(dim) is not int or dim <= 0:
            raise SearchError("invalid provider identity")
        hashes = {cache_key(k, model, dim) for r in eligible for k in r.keys}
        cache = self._load(hashes, model, dim)
        old = set(cache)
        index = Index.build(records, provider, as_of=as_of, cache=cache)
        # Fingerprint the complete corpus (including excluded records), not just keys.
        # Any source version, status, metadata, or raw value change invalidates the
        # snapshot but unchanged key embeddings are still reusable.
        records_digest = _hash(
            _json(
                [
                    {
                        "paragraph_id": r.paragraph_id,
                        "guide_ids": r.guide_ids,
                        "keys": r.keys,
                        "value_sha256": _hash(r.value),
                        "metadata": dict(r.metadata),
                    }
                    for r in sorted(records, key=lambda r: r.paragraph_id)
                ]
            )
        )
        manifest = _json(
            {
                "schema_version": SCHEMA_VERSION,
                "normalizer": NORMALIZER_VERSION,
                "namespace": self.namespace,
                "model": model,
                "dimensions": dim,
                "as_of": as_of.isoformat(),
                "corpus_sha256": records_digest,
                "record_count": len(records),
                "eligible_count": len(eligible),
                "key_hashes": sorted(hashes),
            }
        )
        snapshot_id = _hash(manifest)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for key_hash in sorted(hashes - old):
                payload = _json(list(cache[key_hash]))
                conn.execute(
                    "INSERT OR IGNORE INTO vectors VALUES (?,?,?,?,?,?)",
                    (self.namespace, key_hash, model, dim, payload, _hash(payload)),
                )
                # A concurrent publisher may have won. Validate its payload and
                # reject a conflicting vector rather than silently diverging.
                actual = conn.execute(
                    "SELECT model,dimensions,payload,checksum FROM vectors WHERE namespace=? AND key_hash=?",
                    (self.namespace, key_hash),
                ).fetchone()
                if actual != (model, dim, payload, _hash(payload)):
                    raise SearchError("concurrent cache conflict")
            conn.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)", (self.namespace, snapshot_id, manifest))
            existing = conn.execute(
                "SELECT manifest FROM snapshots WHERE namespace=? AND snapshot_id=?", (self.namespace, snapshot_id)
            ).fetchone()
            if existing != (manifest,):
                raise SearchError("snapshot integrity failure")
        return BuildResult(index, snapshot_id, len(old), len(hashes - old))

    def manifest(self, snapshot_id: str) -> dict:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT manifest FROM snapshots WHERE namespace=? AND snapshot_id=?", (self.namespace, snapshot_id)
            ).fetchone()
        if row is None or _hash(row[0]) != snapshot_id:
            raise SearchError("snapshot missing or corrupt")
        return json.loads(row[0])


class _Connection:
    def __init__(self, path: Path):
        self.path = path

    def __enter__(self) -> sqlite3.Connection:
        self.conn = sqlite3.connect(self.path, timeout=5)
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.conn.commit()
            else:
                self.conn.rollback()
        finally:
            self.conn.close()
