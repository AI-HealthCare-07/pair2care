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
from app.models.user_consents import Agreement, UserConsent
from app.models.users import Gender, User
from app.services.health_log_rules import KST
from scripts.export_feedback import export
from scripts.seed_feedback_cohort import (
    COHORT_DOMAIN,
    check_cohort_allowed,
    checkup_entry_probability,
    checkup_values,
    consent_probability,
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


def test_dropout_assumption_less_interested_people_stay_less() -> None:
    # 가정(시연용): 지금 흡연, 잦은 음주는 덜 남고 가족력이 있으면 더 남음. 확률은 0.05~0.95 안
    base = {"smoking_current": None, "alcohol_frequency": 2, "father_diabetes_history": 0}
    smoker = base | {"smoking_current": 1}
    heavy = base | {"alcohol_frequency": 6}
    family = base | {"father_diabetes_history": 1}
    assert consent_probability(smoker) < consent_probability(base) < consent_probability(family)
    assert checkup_entry_probability(smoker) < checkup_entry_probability(base)
    assert checkup_entry_probability(heavy) < checkup_entry_probability(base)
    worst = smoker | {"alcohol_frequency": 6}
    assert 0.05 <= checkup_entry_probability(worst) <= checkup_entry_probability(family) <= 0.95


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

    async def test_dropout_scenario_leaves_only_stayers_in_pairs(self) -> None:
        now = datetime.now(KST)
        summary = await seed_cohort(now, size=20, is_dropout_scenario=True)

        with tempfile.TemporaryDirectory() as folder:
            counts = await export(Path(folder) / "pairs.csv")

        consented = await UserConsent.filter(
            user__email__endswith=COHORT_DOMAIN, agreement=Agreement.MODEL_IMPROVEMENT, is_agreed=True
        ).count()
        assert summary.users == 20
        assert summary.consented == consented < 20  # 일부는 동의 안 함
        assert summary.checkups < summary.consented  # 동의해도 검진을 안 넣은 사람이 있음
        assert counts["pairs_hypertension"] == summary.checkups  # 쌍 = 동의 + 검진 넣은 사람만

    async def test_default_cohort_is_unchanged_by_scenario_option(self) -> None:
        # 옵션을 안 켜면 지난번과 같은 무리 (같은 시드 → 같은 결과)
        now = datetime.now(KST)
        summary = await seed_cohort(now, size=12)
        assert (summary.consented, summary.checkups) == (12, 12)
