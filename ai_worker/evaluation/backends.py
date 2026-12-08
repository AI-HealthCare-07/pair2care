"""Adapter boundary for RAG, CAG and lightweight KAG; never receives labels."""

from typing import Any, Protocol

from ai_worker.tasks.llm_recommendation import (
    Evidence,
    RecommendationResult,
    Selector,
    clean_facts,
    generate_recommendation,
    retrieve_guides,
)


class EvaluationBackend(Protocol):
    name: str
    version: str
    external_calls: bool

    def retrieve(self, kind: str, facts: dict[str, Any], guides: list[Evidence]) -> list[Evidence]: ...

    async def generate(
        self, kind: str, facts: dict[str, Any], *, selector: Selector, guides: list[Evidence]
    ) -> RecommendationResult: ...


class ProductionBackend:
    name = "production:verified-guides"
    version = "1"
    external_calls = False

    def retrieve(self, kind: str, facts: dict[str, Any], guides: list[Evidence]) -> list[Evidence]:
        return retrieve_guides(kind, clean_facts(facts), guides)

    async def generate(
        self, kind: str, facts: dict[str, Any], *, selector: Selector, guides: list[Evidence]
    ) -> RecommendationResult:
        return await generate_recommendation(kind, facts, selector=selector, guides=guides)
