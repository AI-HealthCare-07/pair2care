"""재학습 흐름 시연용 가상 사용자 무리 (docs/feedback-loop.md "시연은 가상 데이터로 흐름만", NFR-018).

데모 계정(@example.com)은 재학습 쌍에서 빠지므로, 쌍이 실제로 만들어지는 가상 사용자를 로컬 DB에만 넣음.
  - 사용자마다: 모델 개선 동의 → 가입 설문(실제 모델로 예측) → 0~25일 뒤 검진 1건
  - 검진 수치(정답)는 그 사람의 설문 예측 확률로 뽑음 → 예측이 잘 맞는 "이상적인" 사용자라 성능 평가용이 아니라 흐름 확인용
  - 일부는 혈압만 넣어서 당뇨 정답이 없는 경우(쌍 안 만듦)도 섞음
  - 이메일 도메인 COHORT_DOMAIN으로 구분, 다시 돌리면 지우고 새로 만듦 (같은 시드면 같은 결과)
**ENV=local에서만** 돌아감 (가상 사용자가 실제 사용자처럼 세어져서 운영·개발 서버에 넣으면 안 됨).

실행 (레포 루트, MySQL이 떠 있는 로컬):
    DB_HOST=localhost uv run --env-file envs/.local.env python -m scripts.seed_feedback_cohort
    COHORT_SIZE=500 ... (기본 300명)
그다음 쌍 뽑기: DB_HOST=localhost uv run --env-file envs/.local.env python -m scripts.export_feedback
"""

import asyncio
import os
import random
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Final

from tortoise import Tortoise

from app.core import config
from app.core import default_logger as logger
from app.core.config import Env
from app.core.db.databases import TORTOISE_ORM
from app.dtos.auth import ConsentItem, SignUpRequest
from app.dtos.checkup_records import CheckupRecordCreateRequest
from app.dtos.health_profiles import HealthProfileCreateRequest
from app.models.checkup_records import CheckupRecord
from app.models.health_profiles import HealthProfile, SurveyKind
from app.models.risk_predictions import Disease, PredictionMethod, RiskPrediction
from app.models.user_consents import Agreement, UserConsent
from app.models.users import Gender, User
from app.services.auth import AuthService
from app.services.checkup_records import CheckupRecordService
from app.services.health_log_rules import KST
from app.services.health_profiles import HealthProfileService
from app.services.survey.questions import SURVEY_VERSION
from app.services.survey.validation import resolve_answers

COHORT_DOMAIN: Final = "@cohort.pair2care.kr"  # 가상 사용자 표시 (export_feedback이 빼는 @example.com이 아님)
DEFAULT_SIZE: Final = 300
RANDOM_SEED: Final = 42
CONSENT_DAYS_AGO: Final = 45
SURVEY_DAYS_AGO: Final = 30
MAX_CHECKUP_GAP_DAYS: Final = 25  # 설문 뒤 검진까지 (짝 기준 30일 안)
BP_ONLY_RATE: Final = 0.15  # 혈당 없이 혈압만 넣는 비율 → 당뇨 정답 없음


@dataclass(frozen=True)
class CohortSummary:
    users: int
    checkups: int
    hypertension_positive: int
    diabetes_positive: int
    diabetes_unlabeled: int


def check_cohort_allowed(env: Env) -> None:
    if env != Env.LOCAL:
        raise SystemExit("가상 사용자 무리는 ENV=local에서만 넣어요 (실제 사용자처럼 세어져서 서버에는 넣지 않음).")


def random_answers(rng: random.Random, gender: Gender) -> dict[str, Any]:
    """가입 설문 21문항 중 모델에 들어가는 답을 고르게 섞음 (건너뛰기 규칙에 맞게)."""
    is_male = gender == Gender.MALE
    height = round(rng.gauss(172 if is_male else 159, 6), 1)
    bmi = min(max(rng.gauss(24.5, 3.2), 17.5), 36.0)
    answers: dict[str, Any] = {
        "height_cm": height,
        "weight_kg": round(bmi * (height / 100) ** 2, 1),
        "waist_cm": None,
        **{
            f"{who}_{disease}_history": 1 if rng.random() < rate else 0
            for who, rate in (("father", 0.15), ("mother", 0.18), ("sibling", 0.1))
            for disease in ("diabetes", "hypertension")
        },
        "heated_tobacco": 8,
        "liquid_ecig": 8,
        "is_hypertension_diagnosed": False,
        "is_diabetes_diagnosed": False,
        "is_pregnant": None if is_male else False,
    }
    if rng.random() < 0.15:  # 술 마셔 본 적 없음
        answers |= {"alcohol_ever": 1, "alcohol_frequency": None, "alcohol_amount": None, "binge_frequency": None}
    else:
        answers |= {
            "alcohol_ever": 2,
            "alcohol_frequency": rng.randint(2, 6),
            "alcohol_amount": rng.randint(1, 5),
            "binge_frequency": rng.randint(1, 5),
        }
    smoking = rng.random()
    if smoking < (0.45 if is_male else 0.85):  # 피운 적 없음
        answers |= {"smoking_lifetime": 3, "smoking_current": None, "cigarettes_per_day": None}
    elif smoking < (0.7 if is_male else 0.93):  # 끊음
        answers |= {"smoking_lifetime": 2, "smoking_current": 3, "cigarettes_per_day": None}
    else:
        answers |= {
            "smoking_lifetime": 2,
            "smoking_current": rng.choice([1, 2]),
            "cigarettes_per_day": rng.randint(3, 20),
        }
    resolve_answers(SurveyKind.ONBOARDING, gender, dict(answers))  # 규칙에 안 맞으면 여기서 바로 실패 (시드 버그)
    return answers


def checkup_values(rng: random.Random, hypertension_risk: float, diabetes_risk: float) -> dict[str, Any]:
    """설문 예측 확률대로 정답을 뽑아 그에 맞는 수치를 만듦 (정답 기준은 export_feedback과 같음: 130/80, 100·5.7)."""
    is_high_bp = rng.random() < hypertension_risk
    values: dict[str, Any] = (
        {"systolic_bp": rng.randint(130, 150), "diastolic_bp": rng.randint(82, 95)}
        if is_high_bp
        else {"systolic_bp": rng.randint(105, 125), "diastolic_bp": rng.randint(65, 78)}
    )
    if rng.random() >= BP_ONLY_RATE:
        is_high_glucose = rng.random() < diabetes_risk
        values |= (
            {"fasting_glucose": rng.randint(100, 125), "hba1c": round(rng.uniform(5.7, 6.3), 1)}
            if is_high_glucose
            else {"fasting_glucose": rng.randint(80, 99), "hba1c": round(rng.uniform(4.8, 5.6), 1)}
        )
    return values


def model_risks(rows: list[RiskPrediction]) -> dict[Disease, float]:
    """두 질환의 예측 확률 (점수 ÷ 100). 한 질환이라도 없으면 멈춤 (없는 예측을 확률 0으로 바꾸지 않게, #252 CodeRabbit)."""
    risks = {row.disease: row.score / 100 for row in rows if row.score is not None}
    missing = [disease.value for disease in (Disease.DIABETES, Disease.HYPERTENSION) if disease not in risks]
    if missing:
        raise SystemExit(f"가상 사용자의 모델 예측이 없어요: {', '.join(missing)} (나이·진단 규칙을 확인해 주세요)")
    return risks


def at_day(now: datetime, days_ago: int, hour: int) -> datetime:
    return datetime.combine((now - timedelta(days=days_ago)).date(), time(hour), tzinfo=KST)


async def delete_cohort() -> int:
    """이전에 넣은 가상 사용자를 지움 (설문·검진·예측·동의는 CASCADE)."""
    return await User.filter(email__endswith=COHORT_DOMAIN).delete()


async def create_member(index: int, rng: random.Random, now: datetime) -> dict[str, Any]:
    gender = rng.choice([Gender.MALE, Gender.FEMALE])
    birthday = date(now.year - rng.randint(31, 69), rng.randint(1, 12), rng.randint(1, 28))  # 만 30~68세 (예측 대상)
    request = SignUpRequest(
        email=f"cohort-{index:04d}{COHORT_DOMAIN}",
        password=f"Cohort{secrets.token_hex(4)}7!",  # 로그인할 일 없는 가상 사용자. 숫자 1개는 꼭 넣음 (가입 규칙, #252 CodeRabbit)
        nickname=f"가상{index:04d}",
        gender=gender,
        birthday=birthday,
        consents=[ConsentItem(agreement=item, is_agreed=True, version=config.TERMS_VERSION) for item in Agreement],
    )
    user = await AuthService().signup(request)
    await UserConsent.filter(user_id=user.id).update(created_at=at_day(now, CONSENT_DAYS_AGO, 9))

    survey = HealthProfileCreateRequest(
        kind=SurveyKind.ONBOARDING, survey_version=SURVEY_VERSION, **random_answers(rng, gender)
    )
    created = await HealthProfileService().create(user, survey)
    if created["prediction_error"]:
        raise SystemExit(
            "모델 예측이 실패했어요. 모델 파일을 확인한 뒤 다시 돌려 주세요 (가상 사용자는 다시 돌리면 지우고 새로 만듦)."
        )
    surveyed_at = at_day(now, SURVEY_DAYS_AGO, 9)
    await HealthProfile.filter(id=created["health_profile"]["id"]).update(created_at=surveyed_at)
    await RiskPrediction.filter(user_id=user.id).update(created_at=surveyed_at)

    risks = model_risks(await RiskPrediction.filter(user_id=user.id, method=PredictionMethod.MODEL))
    values = checkup_values(rng, risks[Disease.HYPERTENSION], risks[Disease.DIABETES])
    gap = rng.randint(0, MAX_CHECKUP_GAP_DAYS)
    last_row = await RiskPrediction.filter(user_id=user.id).order_by("-id").first()
    last_id = last_row.id if last_row else 0
    checkup = await CheckupRecordService().create(
        user, CheckupRecordCreateRequest(checked_on=(surveyed_at + timedelta(days=gap)).date(), **values)
    )
    checked_at = at_day(now, SURVEY_DAYS_AGO - gap, 19)
    await CheckupRecord.filter(id=checkup["checkup_record"]["id"]).update(created_at=checked_at)
    await RiskPrediction.filter(user_id=user.id, id__gt=last_id).update(created_at=checked_at)  # 검진으로 다시 한 예측
    return values


async def seed_cohort(now: datetime, size: int, seed: int = RANDOM_SEED) -> CohortSummary:
    rng = random.Random(seed)
    await delete_cohort()
    checkups = [await create_member(index, rng, now) for index in range(size)]
    return CohortSummary(
        users=size,
        checkups=len(checkups),
        hypertension_positive=sum(v["systolic_bp"] >= 130 for v in checkups),
        diabetes_positive=sum(v.get("fasting_glucose", 0) >= 100 for v in checkups),
        diabetes_unlabeled=sum("fasting_glucose" not in v for v in checkups),
    )


async def main() -> None:
    check_cohort_allowed(config.ENV)
    size = int(os.environ.get("COHORT_SIZE", DEFAULT_SIZE))
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        summary = await seed_cohort(datetime.now(KST), size)
    finally:
        await Tortoise.close_connections()
    logger.info("가상 사용자 무리 준비 완료: %s (다음: scripts.export_feedback으로 쌍 뽑기)", summary)


if __name__ == "__main__":
    asyncio.run(main())
