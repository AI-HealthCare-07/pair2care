"""Phase 3 local prototype. No external API adapter or production writes."""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Protocol


class SearchError(ValueError):
    pass


class Embedder(Protocol):
    model: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...


GUIDES = frozenset(
    {
        "htn_less_salt",
        "htn_movement",
        "dm_reduce_added_sugar",
        "dm_more_fiber",
        "prevention_walk",
        "prevention_tobacco_support",
        "prevention_keep_walking",
        "prevention_strength_plan",
        "prevention_sleep_routine",
        "prevention_alcohol_plan",
    }
)
SIGNALS = frozenset(
    {
        "is_hypertension_diagnosed",
        "is_hypertension_risk_elevated",
        "is_diabetes_diagnosed",
        "is_diabetes_risk_elevated",
        "has_zero_walk_days",
        "has_walk_days",
        "is_current_smoker",
        "has_fewer_strength_days",
        "has_short_weekday_sleep",
        "has_reported_alcohol",
    }
)
META_FIELDS = frozenset(
    {
        "source_id",
        "source_title",
        "source_url",
        "locator",
        "published_at",
        "updated_at",
        "retrieved_at",
        "source_version",
        "content_sha256",
        "status",
        "rights_status",
        "key_external_approved",
    }
)


def normalize(text: str) -> str:
    if not isinstance(text, str):
        raise SearchError("invalid text")
    normalized = unicodedata.normalize("NFC", " ".join(text.split()).casefold())
    if not normalized:
        raise SearchError("empty text")
    return normalized


def unit_vector(values: Sequence[float], dimensions: int | None = None) -> tuple[float, ...]:
    if not values or (dimensions is not None and len(values) != dimensions):
        raise SearchError("invalid dimensions")
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
        raise SearchError("invalid vector values")
    scale = max(abs(v) for v in values)
    if not scale:
        raise SearchError("zero vector")
    scaled = [v / scale for v in values]
    norm = math.hypot(*scaled)
    return tuple(v / norm for v in scaled)


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    return max(-1.0, min(1.0, math.fsum(x * y for x, y in zip(a, b, strict=True))))


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    return dot(unit_vector(a), unit_vector(b, len(a)))


def cache_key(key: str, model: str, dimensions: int) -> str:
    payload = json.dumps(["nfc-casefold-v1", model, dimensions, normalize(key)], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def parse_date(value: object, *, nullable: bool = False) -> date | None:
    if value is None and nullable:
        return None
    try:
        if not isinstance(value, str):
            raise ValueError
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except ValueError as exc:
        raise SearchError("invalid date") from exc


def _validate_metadata(meta: object, value: str) -> None:
    if not isinstance(meta, dict) or set(meta) != META_FIELDS:
        raise SearchError("invalid metadata")
    for k in ("source_id", "source_title", "source_url", "locator", "source_version"):
        if not isinstance(meta[k], str) or not meta[k].strip():
            raise SearchError("invalid source metadata")
    if not meta["source_url"].startswith(("https://", "http://")):
        raise SearchError("invalid source URL")
    if meta["content_sha256"] != hashlib.sha256(value.encode()).hexdigest():
        raise SearchError("content hash mismatch")
    if (
        meta["status"] not in ("active", "retired", "pending_review")
        or meta["rights_status"] not in ("approved_local", "approved_external", "pending", "denied")
        or type(meta["key_external_approved"]) is not bool
    ):
        raise SearchError("invalid review metadata")
    parse_date(meta["published_at"], nullable=True)
    parse_date(meta["updated_at"], nullable=True)
    parse_date(meta["retrieved_at"])


@dataclass(frozen=True)
class Record:
    paragraph_id: str
    guide_ids: tuple[str, ...]
    keys: tuple[str, ...]
    value: str
    metadata: Mapping[str, object]

    @classmethod
    def from_dict(cls, data: dict) -> Record:
        if set(data) != {"paragraph_id", "guide_ids", "keys", "value", "metadata"}:
            raise SearchError("invalid record fields")
        pid, gids, keys, value, meta = (data[k] for k in ("paragraph_id", "guide_ids", "keys", "value", "metadata"))
        if not isinstance(pid, str) or not pid.strip() or not isinstance(value, str) or not value.strip():
            raise SearchError("invalid ID or value")
        if not isinstance(gids, list) or not gids or any(not isinstance(g, str) or g not in GUIDES for g in gids):
            raise SearchError("invalid guide IDs")
        if len(set(gids)) != len(gids) or not isinstance(keys, list) or not keys:
            raise SearchError("invalid guide IDs or keys")
        normalized = tuple(sorted({normalize(k) for k in keys}))
        _validate_metadata(meta, value)
        return cls(pid, tuple(sorted(gids)), normalized, value, MappingProxyType(dict(meta)))

    def eligible(self, as_of: date) -> bool:
        m = self.metadata
        dates = [parse_date(m[k], nullable=True) for k in ("published_at", "updated_at", "retrieved_at")]
        return (
            m["status"] == "active"
            and m["rights_status"] in ("approved_local", "approved_external")
            and m["key_external_approved"] is True
            and all(d is None or d <= as_of for d in dates)
        )


@dataclass(frozen=True)
class Hit:
    paragraph_id: str
    guide_ids: tuple[str, ...]
    score: float
    matched_key: str
    matched_query: str
    value: str
    metadata: Mapping[str, object]


def _identity(provider: Embedder) -> tuple[str, int]:
    if (
        not isinstance(provider.model, str)
        or not provider.model.strip()
        or type(provider.dimensions) is not int
        or provider.dimensions <= 0
    ):
        raise SearchError("invalid provider identity")
    return provider.model, provider.dimensions


def _vectors(provider: Embedder, texts: Sequence[str]) -> list[tuple[float, ...]]:
    if not texts:
        return []
    try:
        raw = provider.embed(texts)
        if len(raw) != len(texts):
            raise SearchError("provider count mismatch")
        return [unit_vector(v, provider.dimensions) for v in raw]
    except Exception as exc:
        raise SearchError("embedding failed") from exc


@dataclass(frozen=True)
class Index:
    records: tuple[Record, ...]
    vectors: Mapping[str, tuple[float, ...]]
    model: str
    dimensions: int

    @classmethod
    def build(cls, records: Iterable[Record], provider: Embedder, *, as_of: date, cache: dict | None = None) -> Index:
        model, dim = _identity(provider)
        records = tuple(records)
        if len({r.paragraph_id for r in records}) != len(records):
            raise SearchError("duplicate paragraph ID")
        eligible = tuple(r for r in records if r.eligible(as_of))
        keys = sorted({k for r in eligible for k in r.keys})
        cache = {} if cache is None else cache
        vectors = {}
        missing = []
        for k in keys:
            ck = cache_key(k, model, dim)
            if ck in cache:
                vectors[k] = unit_vector(cache[ck], dim)
            else:
                missing.append(k)
        new = _vectors(provider, missing)
        for k, v in zip(missing, new, strict=True):
            vectors[k] = v
            cache[cache_key(k, model, dim)] = v
        return cls(eligible, MappingProxyType(vectors), model, dim)

    def search(
        self,
        queries: Iterable[str],
        provider: Embedder,
        *,
        allowed_guide_ids: Iterable[str],
        as_of: date,
        top_k: int = 3,
        min_score: float = -1.0,
    ) -> list[Hit]:
        if type(top_k) is not int or top_k <= 0 or type(min_score) not in (int, float) or not -1 <= min_score <= 1:
            raise SearchError("invalid search config")
        if _identity(provider) != (self.model, self.dimensions):
            raise SearchError("provider/index mismatch")
        allowed = set(allowed_guide_ids)
        if not allowed <= GUIDES:
            raise SearchError("unknown guide ID")
        candidates = [r for r in self.records if allowed.intersection(r.guide_ids) and r.eligible(as_of)]
        if not candidates:
            return []
        queries = sorted({normalize(q) for q in queries})
        if not queries:
            return []
        q_vectors = _vectors(provider, queries)
        hits = []
        for r in candidates:
            # sorted order makes ties deterministic within each paragraph
            score, k, q = min(
                ((-dot(self.vectors[k], v), k, q) for k in r.keys for q, v in zip(queries, q_vectors, strict=True))
            )
            score = -score
            if score >= min_score:
                hits.append(
                    Hit(
                        r.paragraph_id,
                        tuple(sorted(allowed.intersection(r.guide_ids))),
                        score,
                        k,
                        q,
                        r.value,
                        r.metadata,
                    )
                )
        return sorted(hits, key=lambda h: (-h.score, h.paragraph_id))[:top_k]


def build_queries(facts: Mapping[str, object], templates: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    # templates are local reviewed config; raw fact values never enter output.
    queries = {
        normalize(q) for signal in sorted(SIGNALS) if facts.get(signal) is True for q in templates.get(signal, ())
    }
    return tuple(sorted(queries))


@dataclass(frozen=True)
class ShadowResult:
    status: str
    hits: tuple[Hit, ...]
    legacy_unchanged: bool = True


def shadow_search(index: Index, queries: Iterable[str], provider: Embedder, **kwargs) -> ShadowResult:
    try:
        hits = tuple(index.search(queries, provider, **kwargs))
        return ShadowResult("ok" if hits else "no_hit", hits)
    except Exception:
        # Shadow path has no side effects on legacy recommendation; avoid raw error/PHI.
        return ShadowResult("error", ())
