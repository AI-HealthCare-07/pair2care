"""Validation for the team's v2 dataset field names."""

import json
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai_worker.tasks.llm_recommendation import clean_facts


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EvaluationCase(StrictModel):
    case_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    facts: dict[str, bool | int | float | str]
    allowed_ids: list[str]
    forbidden_ids: list[str]
    expected_top_ids: list[str]
    expect_no_evidence: bool

    @model_validator(mode="after")
    def validate_labels(self) -> Self:
        groups = (self.allowed_ids, self.forbidden_ids, self.expected_top_ids)
        if any(len(ids) != len(set(ids)) or any(not value.strip() for value in ids) for ids in groups):
            raise ValueError("guide IDs must be nonempty and unique")
        allowed, forbidden, top = map(set, groups)
        if allowed & forbidden or not top <= allowed:
            raise ValueError("allowed/forbidden overlap or expected_top_ids outside allowed_ids")
        if self.expect_no_evidence != (not allowed) or bool(top) != bool(allowed):
            raise ValueError("abstention, allowed_ids and expected_top_ids are inconsistent")
        return self

    @model_validator(mode="after")
    def validate_facts(self) -> Self:
        cleaned = clean_facts(self.facts)
        if cleaned != self.facts or any(
            isinstance(cleaned[key], bool) and type(value) is not bool for key, value in self.facts.items()
        ):
            raise ValueError("facts must contain supported, valid numeric/boolean signals only")
        if self.facts.get("has_zero_walk_days") and self.facts.get("has_walk_days"):
            raise ValueError("contradictory walk signals")
        days = self.facts.get("walk_days_this_week")
        if days is not None:
            for key, expected in (("has_zero_walk_days", days == 0), ("has_walk_days", days > 0)):
                if key in self.facts and self.facts[key] != expected:
                    raise ValueError("walk count contradicts signal")
        for disease in ("hypertension", "diabetes"):
            level = self.facts.get(f"{disease}_risk_level")
            elevated = self.facts.get(f"is_{disease}_risk_elevated")
            if level is not None and elevated is not None and elevated != (level in {"CAUTION", "HIGH"}):
                raise ValueError("risk level contradicts elevated signal")
        return self


class EvaluationDataset(StrictModel):
    dataset_version: str = Field(min_length=1)
    kind: Literal["DAILY_ACTION"]
    based_on: dict[str, Any] = Field(default_factory=dict)
    priority: list[str] = Field(default_factory=list)
    fields: dict[str, str] = Field(default_factory=dict)
    cases: list[EvaluationCase] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_cases(self) -> Self:
        if len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("duplicate case_id")
        return self


def load_dataset(path: Path) -> EvaluationDataset:
    return EvaluationDataset.model_validate(json.loads(path.read_text(encoding="utf-8")))
