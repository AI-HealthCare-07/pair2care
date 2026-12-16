"""Small CI smoke checks for the default-off shadow integration."""

from datetime import date

import pytest

from ai_worker.tasks.retrieval import shadow_runtime
from ai_worker.tasks.retrieval.core import SearchError, cosine


def test_shadow_defaults_to_off(monkeypatch):
    monkeypatch.delenv("PAIR2CARE_SHADOW_ENABLED", raising=False)
    assert shadow_runtime.initialize_from_env() == "disabled"
    shadow_runtime.observe_daily_candidates("DAILY_ACTION", {}, ())
    assert shadow_runtime.aggregate_counts() == {"status": "disabled", "counts": {}}


def test_shadow_missing_bundle_fails_closed(monkeypatch):
    monkeypatch.setenv("PAIR2CARE_SHADOW_ENABLED", "1")
    monkeypatch.delenv("PAIR2CARE_SHADOW_BUNDLE", raising=False)
    assert shadow_runtime.initialize_from_env(today=date(2026, 12, 16)) == "unavailable"
    assert shadow_runtime.aggregate_counts()["counts"] == {}
    monkeypatch.setenv("PAIR2CARE_SHADOW_ENABLED", "0")
    shadow_runtime.initialize_from_env()


def test_cosine_and_invalid_vector():
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    with pytest.raises(SearchError):
        cosine([0, 0], [1, 0])
