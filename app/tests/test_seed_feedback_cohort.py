"""재학습 흐름 시연용 가상 사용자 무리 → 쌍 뽑기까지 (가상 데이터)."""

import csv
import random
import tempfile
from datetime import datetime
from pathlib import Path

import pytest
from tortoise.contrib.test import TestCase

from app.core.config import Env
from app.models.risk_predictions import Disease, RiskLevel, RiskPrediction
from app.models.users import Gender, User
from app.services.health_log_rules import KST
from scripts.export_feedback import export
from scripts.seed_feedback_cohort import (
    COHORT_DOMAIN,
    check_cohort_allowed,
    checkup_values,
    model_risks,
    random_answers,
    seed_cohort,
)


def test_only_local() -> None:
    check_cohort_allowed(Env.LOCAL)
    for env in (Env.DEV, Env.PROD):
        with pytest.raises(SystemExit):
            check_cohort_allowed(env)


def test_random_answers_always_pass_survey_rules() -> None:
    rng = random.Random(0)
    for _ in range(300):
        random_answers(rng, rng.choice([Gender.MALE, Gender.FEMALE]))  # 규칙 위반이면 resolve_answers가 실패


def test_checkup_values_follow_risk() -> None:
    rng = random.Random(0)
    always_high = [checkup_values(rng, 1.0, 1.0) for _ in range(50)]
    never_high = [checkup_values(rng, 0.0, 0.0) for _ in range(50)]
    assert all(v["systolic_bp"] >= 130 for v in always_high)
    assert all(v["systolic_bp"] < 130 and v["diastolic_bp"] < 80 for v in never_high)
    assert all(v["fasting_glucose"] >= 100 for v in always_high if "fasting_glucose" in v)
    assert any("fasting_glucose" not in v for v in always_high + never_high)  # 혈압만 넣은 사람도 있음


def test_missing_prediction_stops_instead_of_zero_risk() -> None:
    diabetes = RiskPrediction(disease=Disease.DIABETES, score=0, level=RiskLevel.LOW)
    hypertension = RiskPrediction(disease=Disease.HYPERTENSION, score=42, level=RiskLevel.CAUTION)
    assert model_risks([diabetes, hypertension]) == {Disease.DIABETES: 0.0, Disease.HYPERTENSION: 0.42}  # 0점은 그대로
    with pytest.raises(SystemExit):
        model_risks([hypertension])  # 당뇨 예측 없음


class TestFeedbackCohort(TestCase):
    async def test_cohort_becomes_feedback_pairs(self) -> None:
        now = datetime.now(KST)
        await seed_cohort(now, size=12)
        summary = await seed_cohort(now, size=12)  # 다시 돌려도 지우고 새로 만듦

        with tempfile.TemporaryDirectory() as folder:  # 테스트를 동시에 돌려도 안 겹치게 (#252 지연 리뷰)
            path = Path(folder) / "pairs.csv"
            counts = await export(path)
            rows = list(csv.DictReader(path.open(encoding="utf-8")))

        assert await User.filter(email__endswith=COHORT_DOMAIN).count() == 12
        assert counts["pairs_hypertension"] == 12  # 모두 설문 뒤 25일 안 검진 → 혈압 쌍 1개씩
        assert counts["pairs_diabetes"] == 12 - summary.diabetes_unlabeled
        assert sum(row["label"] == "1" for row in rows if row["disease"] == "HYPERTENSION") == (
            summary.hypertension_positive
        )
