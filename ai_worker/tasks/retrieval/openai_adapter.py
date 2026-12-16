"""Explicit opt-in, allowlisted text-only OpenAI embeddings. No automatic retry."""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import httpx

from .core import SearchError, normalize, unit_vector

URL = "https://api.openai.com/v1/embeddings"
MODEL = "text-embedding-3-small"


class AdapterError(SearchError):
    """Fixed category only; never retain a response body or raw input."""


@dataclass
class Usage:
    attempts: int = 0
    successes: int = 0
    prompt_tokens: int = 0
    reserved_bytes: int = 0
    unknown_usage_attempts: int = 0


class OpenAIEmbedder:
    model = MODEL

    def __init__(
        self,
        *,
        approved_texts: Iterable[str],
        enabled: bool = False,
        dimensions: int = 1536,
        batch_size: int = 16,
        max_requests: int = 8,
        max_input_bytes: int = 8192,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ):
        if enabled is not True:
            raise AdapterError("live_disabled")
        self._key = os.getenv("OPENAI_API_KEY", "").strip()
        if not self._key:
            raise AdapterError("missing_api_key")
        if (
            type(dimensions) is not int
            or not 1 <= dimensions <= 1536
            or type(batch_size) is not int
            or not 1 <= batch_size <= 64
            or type(max_requests) is not int
            or not 1 <= max_requests <= 100
            or type(max_input_bytes) is not int
            or not 1 <= max_input_bytes <= 100000
            or type(timeout) not in (float, int)
            or not 0 < timeout <= 60
        ):
            raise AdapterError("invalid_configuration")
        self.dimensions = dimensions
        self.batch_size = batch_size
        self.max_requests = max_requests
        self.max_input_bytes = max_input_bytes
        self._allowed = frozenset(normalize(t) for t in approved_texts)
        self.usage = Usage()
        self._blocked = False
        self._client = httpx.Client(timeout=timeout, transport=transport, trust_env=False, follow_redirects=False)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._client.close()

    def _prepare_batches(self, texts: Sequence[str]) -> list[list[str]]:
        if self._blocked:
            raise AdapterError("adapter_blocked")
        if isinstance(texts, str):
            raise AdapterError("invalid_input")
        texts = [normalize(t) for t in texts]
        if not texts:
            return []
        if any(t not in self._allowed for t in texts):
            raise AdapterError("unapproved_text")
        sizes = [len(t.encode("utf-8")) for t in texts]
        if any(s > 512 for s in sizes):
            raise AdapterError("input_too_long")
        batches = [texts[i : i + self.batch_size] for i in range(0, len(texts), self.batch_size)]
        # Reserve the entire operation before any external call. Byte budget is
        # a conservative local input cap, not a provider-guaranteed dollar cap.
        if (
            self.usage.attempts + len(batches) > self.max_requests
            or self.usage.reserved_bytes + sum(sizes) > self.max_input_bytes
        ):
            raise AdapterError("budget_exceeded")
        return batches

    def embed(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        batches = self._prepare_batches(texts)
        output = []
        for batch in batches:
            self.usage.attempts += 1
            self.usage.reserved_bytes += sum(len(t.encode("utf-8")) for t in batch)
            usage_known = False
            try:
                response = self._client.post(
                    URL,
                    headers={"Authorization": f"Bearer {self._key}"},
                    json={
                        "model": self.model,
                        "input": batch,
                        "dimensions": self.dimensions,
                        "encoding_format": "float",
                    },
                )
                if response.status_code != 200:
                    category = {
                        400: "invalid_request",
                        401: "authentication",
                        403: "permission",
                        429: "rate_limit_or_quota",
                    }.get(response.status_code, "http_error")
                    raise AdapterError(category)
                payload = response.json()
                usage = payload["usage"]["prompt_tokens"]
                if type(usage) is not int or usage < 0 or payload["usage"]["total_tokens"] != usage:
                    raise AdapterError("invalid_usage")
                self.usage.prompt_tokens += usage
                usage_known = True
                if payload["model"] != self.model or len(payload["data"]) != len(batch):
                    raise AdapterError("response_mismatch")
                vectors = {}
                for row in payload["data"]:
                    i = row["index"]
                    if type(i) is not int or i in vectors or not 0 <= i < len(batch):
                        raise AdapterError("invalid_response_index")
                    vectors[i] = unit_vector(row["embedding"], self.dimensions)
                output.extend(vectors[i] for i in range(len(batch)))
                self.usage.successes += 1
            except Exception as exc:
                # No retries; stop this adapter after any failed request. A request
                # with missing usage might still have incurred costs.
                self._blocked = True
                self.usage.unknown_usage_attempts += int(not usage_known)
                category = (
                    str(exc)
                    if isinstance(exc, AdapterError)
                    else (
                        "timeout"
                        if isinstance(exc, httpx.TimeoutException)
                        else "network_error"
                        if isinstance(exc, httpx.RequestError)
                        else "invalid_response"
                    )
                )
                raise AdapterError(category) from None
        return output
