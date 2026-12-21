"""서비스 입력 vs 학습 평균 비교 (scripts/check_input_drift.py, 가상 데이터)."""

import json
import math
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import ANY, AsyncMock, patch

import pytest
from tortoise.contrib.test import TestCase

from app.dtos.checkup_records import CheckupRecordCreateRequest
from app.models.risk_predictions import Disease, PredictionMethod, RiskPrediction
from app.models.user_consents import Agreement, UserConsent
from app.models.users import User
from app.services.checkup_records import CheckupRecordService
from app.services.health_log_rules import KST
from app.services.prediction.features import FEATURE_NAMES
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data
from app.tests.prediction.fixed_models import LOAD_MODEL_TARGET, fixed_model
from app.tests.prediction_apis.test_risk_prediction_api import SURVEY_URL, new_client, onboarding_body
from scripts import check_input_drift
from scripts.check_input_drift import (
    MIN_USERS,
    compare_feature,
    compare_groups,
    compare_inputs,
    current_model_inputs,
    group_report,
    group_summary,
    latest_model_inputs,
    latest_model_inputs_by_user,
    mean_and_sd,
    paired_user_ids,
    proportion_smd,
    report,
    service_user_ids,
    write_summary,
)
from shared import atomic_file

TRAIN_MEANS = {name: 0.0 for name in FEATURE_NAMES} | {"sex": 1.5, "age": 50.0, "bmi": 24.0, "smoking_current": 0.2}


def user_row(**overrides: float) -> dict[str, float]:
    return {name: 0.0 for name in FEATURE_NAMES} | {"sex": 1, "age": 50, "bmi": 24.0} | overrides


def test_summary_uses_shared_atomic_write() -> None:
    # export_feedback을 거치지 않고 shared에서 바로 가져옴: export_feedback의 import를 정리해도 깨지지 않게 (#383 리뷰)
    assert check_input_drift.write_text_atomically is atomic_file.write_text_atomically


def test_proportion_smd_matches_formula() -> None:
    # 흡연 20% vs 40%: (0.4 − 0.2) / √((0.16 + 0.24) / 2)
    assert proportion_smd(0.2, 0.4) == pytest.approx(0.2 / math.sqrt(0.2))
    assert proportion_smd(0.0, 0.0) is None  # 둘 다 0%면 나눌 값이 없음


def test_sex_is_compared_as_female_ratio() -> None:
    # 학습 sex 평균 1.5 = 여성 50%. 사용자 4명 중 여성 1명 = 25%
    row = compare_feature("sex", 1.5, [1, 1, 1, 2])
    assert (row.train_mean, row.user_mean) == (0.5, 0.25)
    assert row.is_flagged


def test_continuous_uses_user_sd_and_small_gap_is_similar() -> None:
    mean, sd = mean_and_sd([48, 50, 52])
    assert (mean, sd) == (50, 2)
    row = compare_feature("age", 50.1, [48, 50, 52])
    assert row.smd == pytest.approx(-0.05)
    assert not row.is_flagged  # |SMD| 0.1 미만이면 비슷


def test_same_user_values_are_not_judged() -> None:
    # 사용자 값이 모두 같으면 SD가 (부동소수 오차로) 거의 0 → SMD를 내지 않음
    row = compare_feature("alcohol_amount", 1.9, [1.8958513396715644] * 40)
    assert row.smd is None and not row.is_flagged


def test_compare_inputs_keeps_feature_order() -> None:
    rows = compare_inputs(TRAIN_MEANS, [user_row(smoking_current=1), user_row()])
    assert [row.feature for row in rows] == list(FEATURE_NAMES)


def test_unused_input_is_not_judged() -> None:
    # 당뇨 모델은 고혈압 가족력 계수가 0 → 차이가 커도 점수 영향이 없어서 "모델 미사용" (#249 성은 리뷰)
    coefficients = {name: 1.0 for name in FEATURE_NAMES} | {"father_hypertension_history": 0.0}
    rows = compare_inputs(TRAIN_MEANS, [user_row(father_hypertension_history=1)] * 2, coefficients)
    unused = next(row for row in rows if row.feature == "father_hypertension_history")
    assert not unused.is_used and not unused.is_flagged
    assert "| 아버지 고혈압 | 0.0% | 100.0% | - | 모델 미사용 |" in report(Disease.DIABETES, MIN_USERS, rows)


def test_current_model_inputs_recomputes_old_rows_with_heated_tobacco() -> None:
    """v2 때 저장된 행(model_inputs 흡연 0)도 inputs로 다시 계산 → 궐련형 전자담배를 쓰면 흡연 1 (v3 means와 같은 뜻)."""
    survey_inputs = {
        "sex": "MALE",
        "age": 45,
        "height_cm": 175.0,
        "weight_kg": 78.2,
        "father_diabetes_history": 0,
        "mother_diabetes_history": 0,
        "sibling_diabetes_history": 8,
        "father_hypertension_history": 1,
        "mother_hypertension_history": 0,
        "sibling_hypertension_history": 8,
        "alcohol_frequency": 3,
        "alcohol_amount": 2,
        "smoking_current": 3,
        "heated_tobacco": 1,
    }
    assert current_model_inputs(survey_inputs)["smoking_current"] == 1
    assert current_model_inputs({**survey_inputs, "heated_tobacco": 3})["smoking_current"] == 0
    with pytest.raises(KeyError):
        current_model_inputs({k: v for k, v in survey_inputs.items() if k != "heated_tobacco"})


def test_report_hides_numbers_when_too_few_users() -> None:
    small = report(Disease.DIABETES, MIN_USERS - 1, [])
    assert "비교하지 않음" in small
    assert "|" not in small  # 적은 인원은 평균도 안 보여 줌

    full = report(Disease.DIABETES, MIN_USERS, compare_inputs(TRAIN_MEANS, [user_row(smoking_current=1)] * 2))
    assert "| 현재 흡연 | 20.0% | 100.0% |" in full
    assert "다름" in full


# ───── 재학습 쌍에 들어간 사람 vs 전체 사용자 (이탈·동의·검진 입력 편향 크기, 12/7 Talos 특강 후속) ─────


def test_group_proportion_compares_paired_to_all() -> None:
    all_inputs = [user_row(smoking_current=1)] * 4 + [user_row()] * 6  # 전체 흡연 40%
    paired = [user_row(smoking_current=1)] + [user_row()] * 4  # 쌍 있는 사람 흡연 20%
    row = next(r for r in compare_groups(all_inputs, paired) if r.feature == "smoking_current")
    assert (row.train_mean, row.user_mean) == pytest.approx((0.4, 0.2))
    assert row.smd == pytest.approx(proportion_smd(0.4, 0.2))
    assert row.is_flagged  # 쌍 쪽에 흡연자가 적음 = 남은 사람 위주로 치우침


def test_group_continuous_uses_all_users_sd() -> None:
    all_inputs = [user_row(age=40), user_row(age=60)]  # 전체 평균 50, 표준편차는 전체 기준
    paired = [user_row(age=60)]
    row = next(r for r in compare_groups(all_inputs, paired) if r.feature == "age")
    _, all_sd = mean_and_sd([40.0, 60.0])
    assert row.smd == pytest.approx((60 - 50) / all_sd)


def test_group_family_with_unknown_rate_uses_all_users_sd() -> None:
    # v4부터 가족력 모름은 0.1381 같은 "예" 비율 → 0/1 공식 p(1−p)로 나누면 퍼짐을 크게 잡아 SMD가 작게 나옴 (#564 리뷰)
    # 전체 1,000명 중 모름 100명, 쌍 300명 중 모름 60명, 나머지 아니요: 실제 표준편차로 나누면 약 0.33 (0/1 공식은 0.097로 통과)
    rate = 0.1381
    all_inputs = [user_row(father_diabetes_history=rate)] * 100 + [user_row()] * 900
    paired = [user_row(father_diabetes_history=rate)] * 60 + [user_row()] * 240
    row = next(r for r in compare_groups(all_inputs, paired) if r.feature == "father_diabetes_history")
    all_mean, all_sd = mean_and_sd([rate] * 100 + [0.0] * 900)
    assert row.smd == pytest.approx((rate * 60 / 300 - all_mean) / all_sd)
    assert row.smd == pytest.approx(0.333, abs=0.001)
    assert row.is_flagged


def test_group_family_with_only_yes_no_keeps_proportion_formula() -> None:
    # 모름이 없으면(0, 1만) 지금처럼 두 비율 공식 (흡연, 성별과 같음)
    all_inputs = [user_row(father_diabetes_history=1)] * 4 + [user_row()] * 6
    paired = [user_row(father_diabetes_history=1)] + [user_row()] * 4
    row = next(r for r in compare_groups(all_inputs, paired) if r.feature == "father_diabetes_history")
    assert row.smd == pytest.approx(proportion_smd(0.4, 0.2))


def test_family_with_unknown_rate_against_train_uses_user_sd() -> None:
    # 학습 쪽은 모델 파일에 평균만 있어서, 나이, BMI처럼 사용자 쪽 표준편차로 나눔 (참고값)
    values = [0.1381] * 3 + [0.0] * 7
    row = compare_feature("father_diabetes_history", 0.1, values)
    user_mean, user_sd = mean_and_sd(values)
    assert (row.train_mean, row.user_mean) == pytest.approx((0.1, user_mean))
    assert row.smd == pytest.approx((user_mean - 0.1) / user_sd)


def test_group_report_needs_enough_paired_users_and_shows_coverage() -> None:
    small = group_report(Disease.DIABETES, 300, MIN_USERS - 1, [])
    assert "비교하지 않음" in small and "|" not in small

    rows = compare_groups([user_row(smoking_current=1)] * 2 + [user_row()] * 2, [user_row()] * 2)
    full = group_report(Disease.DIABETES, 100, MIN_USERS, rows)
    assert f"쌍 있는 사람 {MIN_USERS}명 / 전체 100명" in full
    assert "| 현재 흡연 | 50.0% | 0.0% |" in full


# ───── 집계 JSON (재학습 치우침 검사가 읽는 파일. 30명 미만 숫자 안 남김, 모델 버전, 실행 날짜) ─────
RUN_DATE = date(2026, 12, 10)


def test_group_summary_has_counts_smd_version() -> None:
    rows = compare_groups([user_row(smoking_current=1)] * 4 + [user_row()] * 6, [user_row()] * 5)
    summary = group_summary(Disease.DIABETES, 100, MIN_USERS, rows, "v2")
    assert summary["disease"] == "DIABETES"
    assert summary["model_version"] == "v2"
    assert (summary["n_all"], summary["n_paired"]) == (100, MIN_USERS)
    assert list(summary["inputs"]) == list(FEATURE_NAMES)
    smoking = summary["inputs"]["smoking_current"]
    assert smoking["smd"] == pytest.approx(proportion_smd(0.4, 0.0))
    assert smoking["is_used"] is True


def test_group_summary_hides_smd_when_too_few_paired() -> None:
    rows = compare_groups([user_row(smoking_current=1)] * 4 + [user_row()] * 6, [user_row()] * 5)
    summary = group_summary(Disease.DIABETES, 300, MIN_USERS - 1, rows, "v2")
    assert (summary["n_all"], summary["n_paired"]) == (300, MIN_USERS - 1)
    assert summary["inputs"] is None  # 적은 인원은 SMD도 안 남김 (사람 수는 표처럼 남김)


def test_write_summary_round_trips_without_user_level_keys(tmp_path: Path) -> None:
    rows = compare_groups([user_row(age=40), user_row(age=60)], [user_row(age=60)])
    summaries = [
        group_summary(Disease.DIABETES, 100, MIN_USERS, rows, "v2"),
        group_summary(Disease.HYPERTENSION, 100, MIN_USERS - 1, rows, "v2"),
    ]
    path = tmp_path / "selection_bias.json"
    write_summary(path, summaries, RUN_DATE)
    text = path.read_text(encoding="utf-8")
    assert json.loads(text) == {"run_date": "2026-12-10", "diseases": summaries}
    assert "user_id" not in text and "email" not in text


def test_write_summary_keeps_old_file_when_writing_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 쓰다가 실패하면 옛 요약이 잘린 채 남으면 안 됨 (#355 리뷰, 재학습이 읽는 파일) → 임시 파일에 다 쓴 뒤 한 번에 바꿈
    path = tmp_path / "selection_bias.json"
    path.write_text('{"run_date": "2026-12-01", "diseases": []}', encoding="utf-8")

    def broken_replace(*_: object) -> None:  # 임시 파일까지 다 쓴 뒤 바꾸는 단계에서 실패
        raise OSError(27, "File too large")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError):
        write_summary(path, [], RUN_DATE)
    monkeypatch.undo()

    assert path.read_text(encoding="utf-8") == '{"run_date": "2026-12-01", "diseases": []}'
    assert list(tmp_path.iterdir()) == [path]


@patch(LOAD_MODEL_TARGET, new=fixed_model)
class TestInputDriftQuery(TestCase):
    async def signup_and_survey(self, email: str, weight_kg: float = 78.2) -> int:
        async with new_client() as client:
            await client.post("/api/v1/auth/signup", json=make_signup_data(email))
            login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
            client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
            response = await client.post(SURVEY_URL, json=onboarding_body(weight_kg=weight_kg))
            assert response.status_code == 201
        return (await User.get(email=email)).id

    async def test_latest_row_per_real_user_only(self) -> None:
        real_id = await self.signup_and_survey("drift-real@pair2care.kr")
        test_id = await self.signup_and_survey("drift-test@example.com")
        inactive_id = await self.signup_and_survey("drift-left@pair2care.kr")
        await User.filter(id=inactive_id).update(is_active=False)
        # 같은 사람이 예전에 한 예측(BMI 다름)은 세지 않음
        old = await RiskPrediction.get(user_id=real_id, disease=Disease.DIABETES, method=PredictionMethod.MODEL)
        older = await RiskPrediction.create(
            user_id=real_id,
            health_profile_id=old.health_profile_id,  # type: ignore[attr-defined]
            disease=Disease.DIABETES,
            method=PredictionMethod.MODEL,
            score=old.score,
            level=old.level,
            model_version=old.model_version,
            input_snapshot={"inputs": {}, "model_inputs": {"bmi": 99.0}},
        )
        await RiskPrediction.filter(id=older.id).update(created_at=old.created_at - timedelta(days=30))

        user_ids = await service_user_ids()
        inputs = await latest_model_inputs(Disease.DIABETES, user_ids)

        assert real_id in user_ids and test_id not in user_ids and inactive_id not in user_ids
        assert len(inputs) == 1
        assert inputs[0]["bmi"] != 99.0  # 가장 최근 행

    async def test_person_without_heated_tobacco_answer_is_skipped(self) -> None:
        # 17번 답을 못 찾은 사람만 빠지고 나머지는 KeyError 없이 비교됨, 뺀 개수만 로그 (#486 현영 리뷰)
        kept_id = await self.signup_and_survey("drift-kept@pair2care.kr")
        lost_id = await self.signup_and_survey("drift-lost@pair2care.kr")
        row = await RiskPrediction.get(user_id=lost_id, disease=Disease.DIABETES, method=PredictionMethod.MODEL)
        row.input_snapshot["inputs"].pop("heated_tobacco")
        await row.save(update_fields=["input_snapshot"])

        with (
            patch("scripts.export_feedback.heated_tobacco_answers", AsyncMock(return_value={})),
            patch("scripts.export_feedback.logger.warning") as warning,
        ):
            inputs = await latest_model_inputs_by_user(Disease.DIABETES, [kept_id, lost_id])

        assert set(inputs) == {kept_id}
        warning.assert_called_once_with(ANY, 1)

    async def test_paired_user_ids_follow_feedback_pairing(self) -> None:
        # 재학습 쌍 조건(동의 + 설문 앞뒤 30일 안 검진)을 export_feedback과 같은 함수로 셈
        paired_id = await self.signup_and_survey("drift-paired@pair2care.kr")
        no_checkup_id = await self.signup_and_survey("drift-nocheckup@pair2care.kr")
        no_consent_id = await self.signup_and_survey("drift-noconsent@pair2care.kr")  # 선택 동의 안 함 (가입 기본값)
        for user_id in (paired_id, no_checkup_id):
            await self.agree_model_improvement(user_id)
        for user_id in (paired_id, no_consent_id):
            await self.add_checkup(user_id)

        ids = await paired_user_ids(await service_user_ids())

        assert ids[Disease.HYPERTENSION] == {paired_id}
        assert no_checkup_id not in ids[Disease.DIABETES] and no_consent_id not in ids[Disease.DIABETES]

    async def agree_model_improvement(self, user_id: int) -> None:
        # 설문보다 먼저 동의한 것으로 (동의 전 설문은 쌍에서 빠짐)
        consent = await UserConsent.create(
            user_id=user_id, agreement=Agreement.MODEL_IMPROVEMENT, version="v1", is_agreed=True
        )
        await UserConsent.filter(id=consent.id).update(created_at=datetime.now(KST) - timedelta(days=1))

    async def add_checkup(self, user_id: int) -> None:
        user = await User.get(id=user_id)
        today = datetime.now(KST).date()
        await CheckupRecordService().create(
            user, CheckupRecordCreateRequest(checked_on=today, systolic_bp=150, diastolic_bp=95, fasting_glucose=110)
        )
