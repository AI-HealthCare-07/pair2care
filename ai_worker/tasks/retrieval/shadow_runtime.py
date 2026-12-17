"""Read-only shadow ranking, never makes a network request on a user task."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from threading import Lock
from types import MappingProxyType
from zoneinfo import ZoneInfo

from .core import GUIDES, SIGNALS, Index, Record, SearchError, build_queries, normalize, parse_date, unit_vector

MAX_BYTES = 8 * 1024 * 1024  # Pilot only; larger bundles require measured worker memory.
MAX_RECORDS = 1000
MAX_KEYS = 5000
MAX_DIMENSIONS = 1536
MAX_COMPARISONS = 10000
# Bound scalar multiplications as well as pair count; Python dot is synchronous.
MAX_COORDINATE_PRODUCTS = 1_000_000


@dataclass(frozen=True)
class FrozenProvider:
    model: str
    dimensions: int
    vectors: Mapping[str, tuple[float, ...]]

    def embed(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        return [self.vectors[normalize(text)] for text in texts]


@dataclass
class Observer:
    index: Index
    provider: FrozenProvider
    templates: Mapping[str, tuple[str, ...]]
    as_of: date
    min_score: float
    top_k: int = 3
    _counts: Counter = field(default_factory=Counter, init=False, repr=False)
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)

    def observe(self, kind: str, facts: Mapping[str, object], allowed_ids: Sequence[str], *, today: date) -> None:
        if kind != "DAILY_ACTION":
            return
        outcome = "error"
        try:
            outcome = self._outcome(facts, allowed_ids, today=today)
        except Exception:
            outcome = "error"
        finally:
            with self._lock:
                self._counts[outcome] += 1
                if sum(self._counts.values()) % 20 == 0:
                    logging.getLogger(__name__).info("Retrieval shadow aggregate: %s", dict(self._counts))

    def _queries(self, facts: Mapping[str, object]) -> tuple[str, ...]:
        # Match the existing risk gate: unvalidated risk flags are not search inputs.
        query_facts = dict(facts)
        for disease in ("hypertension", "diabetes"):
            if query_facts.get(f"{disease}_risk_level") not in ("HIGH", "CAUTION"):
                query_facts.pop(f"is_{disease}_risk_elevated", None)
        return build_queries(query_facts, self.templates)

    def _outcome(self, facts: Mapping[str, object], allowed_ids: Sequence[str], *, today: date) -> str:
        if not allowed_ids:
            return "no_candidates"
        if today != self.as_of:
            # The bundle must be explicitly refreshed; do not reuse stale rights metadata.
            return "stale_bundle"
        allowed = frozenset(allowed_ids)
        if not allowed <= GUIDES:
            raise SearchError("unknown allowed guide")
        queries = self._queries(facts)
        if not queries:
            return "no_query"
        candidates = [r for r in self.index.records if allowed.intersection(r.guide_ids)]
        comparisons = len(queries) * sum(len(r.keys) for r in candidates)
        if comparisons > MAX_COMPARISONS or comparisons * self.provider.dimensions > MAX_COORDINATE_PRODUCTS:
            return "work_limit"
        hits = self.index.search(
            queries, self.provider, allowed_guide_ids=allowed, as_of=today, top_k=self.top_k, min_score=self.min_score
        )
        if not hits:
            return "no_hit"
        # No actual IDs, queries, values, scores, or health facts enter metrics.
        return "first_covered" if allowed_ids[0] in hits[0].guide_ids else "first_not_covered"

    def counts(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counts)


def _validate_header(data: dict, today: date, allow_synthetic: bool) -> tuple[str, int, float]:
    if set(data) != {
        "schema_version",
        "scope",
        "as_of",
        "model",
        "dimensions",
        "min_score",
        "records",
        "templates",
        "vectors",
    }:
        raise SearchError("invalid bundle fields")
    if data["schema_version"] != 1 or data["as_of"] != today.isoformat():
        raise SearchError("bundle version or date mismatch")
    if data["scope"] != "approved" and not (allow_synthetic and data["scope"] == "synthetic"):
        raise SearchError("bundle scope not permitted")
    dim = data["dimensions"]
    model = data["model"]
    if type(dim) is not int or not 1 <= dim <= MAX_DIMENSIONS or not isinstance(model, str) or not model:
        raise SearchError("invalid model identity")
    if not allow_synthetic and (model != "text-embedding-3-small" or dim != 1536):
        raise SearchError("unapproved runtime model")
    threshold = data["min_score"]
    if type(threshold) not in (int, float) or not 0 < threshold <= 1:
        raise SearchError("invalid threshold")
    return model, dim, float(threshold)


def _load_records(data: dict, today: date, allow_synthetic: bool) -> tuple[Record, ...]:
    if not isinstance(data["records"], list) or not 0 < len(data["records"]) <= MAX_RECORDS:
        raise SearchError("invalid corpus size")
    records = tuple(Record.from_dict(row) for row in data["records"])
    if not allow_synthetic and any(str(r.metadata["source_id"]).startswith("synthetic") for r in records):
        raise SearchError("synthetic corpus not permitted")
    if any(not r.eligible(today) for r in records):
        raise SearchError("ineligible record in bundle")
    for r in records:
        dates = [parse_date(r.metadata[k], nullable=True) for k in ("published_at", "updated_at", "retrieved_at")]
        known = [d for d in dates if d is not None]
        if known != sorted(known):
            raise SearchError("inconsistent source dates")
    return records


def _load_templates(data: dict) -> dict[str, tuple[str, ...]]:
    if not isinstance(data["templates"], dict) or not data["templates"].keys() <= SIGNALS:
        raise SearchError("invalid template signals")
    templates = {}
    for signal, phrases in data["templates"].items():
        if not isinstance(phrases, list) or not 0 < len(phrases) <= 3:
            raise SearchError("invalid template list")
        templates[signal] = tuple(sorted({normalize(p) for p in phrases}))
    return templates


def load_bundle(path: Path, expected_sha256: str, *, today: date, allow_synthetic: bool = False) -> Observer:
    # Load only during explicit initialization, never on a user request.
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise SearchError("bundle size or hash mismatch")
    data = json.loads(raw)
    model, dim, threshold = _validate_header(data, today, allow_synthetic)
    records = _load_records(data, today, allow_synthetic)
    templates = _load_templates(data)
    texts = {k for r in records for k in r.keys} | {q for qs in templates.values() for q in qs}
    if not 0 < len(texts) <= MAX_KEYS or not isinstance(data["vectors"], dict) or set(data["vectors"]) != texts:
        raise SearchError("bundle vector coverage mismatch")
    vectors = MappingProxyType({k: unit_vector(v, dim) for k, v in data["vectors"].items()})
    provider = FrozenProvider(model, dim, vectors)
    index = Index.build(records, provider, as_of=today)
    return Observer(index, provider, MappingProxyType(templates), today, float(threshold))


_observer: Observer | None = None
_init_status = "disabled"


def initialize_from_env(*, today: date | None = None) -> str:
    """Worker startup only. Explicit opt-in and hash-pinned reviewed offline bundle."""
    global _observer, _init_status
    _observer = None
    _init_status = "disabled"
    if os.getenv("PAIR2CARE_SHADOW_ENABLED") != "1":
        return _init_status
    try:
        _observer = load_bundle(
            Path(os.environ["PAIR2CARE_SHADOW_BUNDLE"]),
            os.environ["PAIR2CARE_SHADOW_SHA256"],
            today=today or datetime.now(ZoneInfo("Asia/Seoul")).date(),
        )
        _init_status = "ready"
    except Exception:
        _init_status = "unavailable"
    return _init_status


def observe_daily_candidates(kind: str, facts: Mapping[str, object], allowed_ids: Sequence[str]) -> None:
    observer = _observer
    if observer is not None and kind == "DAILY_ACTION":
        try:
            observer.observe(kind, facts, allowed_ids, today=datetime.now(ZoneInfo("Asia/Seoul")).date())
        except Exception:
            # Optional observer can never interrupt the existing path.
            pass


def aggregate_counts() -> dict:
    return {"status": _init_status, "counts": _observer.counts() if _observer else {}}
