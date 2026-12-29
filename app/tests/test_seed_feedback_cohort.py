"""재학습 흐름 시연용 가상 사용자 무리 → 쌍 뽑기까지 (가상 데이터)."""

import csv
import math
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
    parse_label_shift,
    random_answers,
    seed_cohort,
    shifted_probability,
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


def test_label_shift_moves_label_probability() -> None:
    # 시연용: 정답을 v2 확률 그대로 뽑으면 재학습이 늘 "그대로 쓰기"라, 확률을 로짓으로 옮겨 뽑는 옵션 (기본 0 = 그대로)
    assert shifted_probability(0.3, 0.0) == 0.3
    assert shifted_probability(0.3, 1.0) == pytest.approx(1 / (1 + math.exp(-(math.log(0.3 / 0.7) + 1.0))))
    assert shifted_probability(0.3, -1.0) < 0.3
    assert 0.0 < shifted_probability(1.0, -1.0) < 1.0  # 점수 100(확률 1)도 옮길 수 있게
    assert shifted_probability(1.0, 0.0) == 1.0


def test_shifted_probability_does_not_overflow_on_large_shift() -> None:
    # 로짓 + 옮김이 아주 작으면 math.exp(−z)가 넘쳐 OverflowError (#355 리뷰) → 넘치지 않는 식으로 0, 1에 붙음
    assert shifted_probability(0.3, -1000.0) == pytest.approx(0.0, abs=1e-12)
    assert shifted_probability(0.3, 1000.0) == pytest.approx(1.0)


def test_label_shift_must_be_a_finite_number() -> None:
    # COHORT_LABEL_SHIFT가 nan, inf면 확률이 NaN이 되어 정답이 전부 0으로 조용히 뽑힘 (#355 리뷰)
    # → DB를 건드리기 전(기존 무리 지우기 전)에 멈춤
    assert parse_label_shift("1.5") == 1.5
    assert parse_label_shift("0") == 0.0
    for text in ("nan", "inf", "-inf", "abc"):
        with pytest.raises(SystemExit):
            parse_label_shift(text)


def test_checkup_values_without_shift_are_unchanged_and_shift_raises_labels() -> None:
    # 옮김 0이면 난수를 더 쓰지 않아서 지금과 똑같은 수치, 옮김을 크게 주면 위험 정답이 늘어남
    rng_before, rng_after = random.Random(1), random.Random(1)
    before = [checkup_values(rng_before, 0.4, 0.4) for _ in range(50)]
    after = [checkup_values(rng_after, 0.4, 0.4, label_shift=0.0) for _ in range(50)]
    assert before == after
    rng_plain, rng_shifted = random.Random(2), random.Random(2)
    plain = [checkup_values(rng_plain, 0.3, 0.3) for _ in range(300)]
    shifted = [checkup_values(rng_shifted, 0.3, 0.3, label_shift=2.0) for _ in range(300)]
    assert sum(v["systolic_bp"] >= 130 for v in shifted) > sum(v["systolic_bp"] >= 130 for v in plain)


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

    async def test_label_shift_is_marked_in_summary(self) -> None:
        # 정답을 옮긴 무리는 요약에 시연용이라고 남김 (실제처럼 읽히지 않게, 12/8 현영 님 조건). 기본 무리는 표시 없음
        now = datetime.now(KST)
        shifted = await seed_cohort(now, size=12, label_shift=1.0)
        assert "정답을 일부러 옮긴 시연용" in shifted.note
        plain = await seed_cohort(now, size=12)
        assert plain.note == ""
