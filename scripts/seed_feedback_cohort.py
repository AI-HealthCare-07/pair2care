"""재학습 흐름 시연용 가상 사용자 무리 (docs/feedback-loop.md "시연은 가상 데이터로 흐름만", NFR-018).

데모 계정(@example.com)은 재학습 쌍에서 빠지므로, 쌍이 실제로 만들어지는 가상 사용자를 로컬 DB에만 넣음.
  - 사용자마다: 모델 개선 동의 → 가입 설문(실제 모델로 예측) → 0~25일 뒤 검진 1건
  - 검진 수치(정답)는 그 사람의 설문 예측 확률로 뽑음 → 예측이 잘 맞는 "이상적인" 사용자라 성능 평가용이 아니라 흐름 확인용
  - 일부는 혈압만 넣어서 당뇨 정답이 없는 경우(쌍 안 만듦)도 섞음
  - 이메일 도메인 COHORT_DOMAIN으로 구분, 다시 돌리면 지우고 새로 만듦 (같은 시드면 같은 결과)
  - 이탈 시나리오 (COHORT_DROPOUT=1, 12/7 Talos 특강 후속 "재학습 이탈 편향"): 모두가 동의하고 검진을 넣는 대신
    건강 관심이 적은 사람은 덜 남고 가족력이 있으면 더 남는다고 **가정**함: 지금 흡연은 동의와 검진 입력을 둘 다 덜 하고,
    잦은 음주는 검진 입력만 덜 함 (동의는 가입할 때 한 번이라 음주는 뒤에 떠나는 쪽으로만 둠, #296 성은 리뷰).
    쌍 있는 사람 vs 전체 차이를 재는 방법(check_input_drift)을 보여 주려는 것이고, 실제 이탈 양상을 잰 값이 아님.
    옵션을 안 켜면 지난번과 같은 무리 (난수를 더 쓰지 않음)
**ENV=local에서만** 돌아감 (가상 사용자가 실제 사용자처럼 세어져서 운영·개발 서버에 넣으면 안 됨).

실행 (레포 루트, MySQL이 떠 있는 로컬):
    DB_HOST=localhost uv run --env-file envs/.local.env python -m scripts.seed_feedback_cohort
    COHORT_SIZE=500 ... (기본 300명), COHORT_DROPOUT=1 ... (이탈 시나리오)
    COHORT_LABEL_SHIFT=1.0 ... (정답 확률을 로짓으로 옮김, 기본 0. 정답이 v2 예측과 같으면 재학습이 늘 "그대로 쓰기"라
    교체 길을 보여 줄 때만 씀. 요약에 "정답을 일부러 옮긴 시연용" 표시)
그다음 쌍 뽑기: DB_HOST=localhost uv run --env-file envs/.local.env python -m scripts.export_feedback
"""

import asyncio
import math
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
# 이탈 시나리오 가정 (시연용 숫자, 근거 있는 값 아님)
BASE_CONSENT: Final = 0.7
BASE_CHECKUP_ENTRY: Final = 0.75
SMOKER_PENALTY: Final = 0.25
HEAVY_DRINKING_PENALTY: Final = 0.2  # 음주 빈도 코드 5 이상 (주 2~3번 이상)
FAMILY_HISTORY_BONUS: Final = 0.1
MIN_PROBABILITY: Final = 0.05
MAX_PROBABILITY: Final = 0.95
# 정답 확률 옮김 (COHORT_LABEL_SHIFT, 시연용): 확률 0, 1을 로짓으로 바꿀 때 무한대가 되지 않게 자르는 폭
LOGIT_EPSILON: Final = 1e-6
SHIFT_NOTE: Final = "정답을 일부러 옮긴 시연용"


@dataclass(frozen=True)
class CohortSummary:
    users: int
    consented: int  # 모델 개선 동의 (이탈 시나리오가 아니면 전원)
    checkups: int
    hypertension_positive: int
    diabetes_positive: int
    diabetes_unlabeled: int
    note: str = ""  # 정답을 옮긴 무리면 "정답을 일부러 옮긴 시연용" (실제처럼 읽히지 않게)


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


def shifted_probability(probability: float, shift: float) -> float:
    """확률을 로짓으로 shift만큼 옮김 (시연용 정답 확률 옮김). shift가 0이면 그대로 돌려줌 (기본 무리는 바뀌지 않음)."""
    if shift == 0:
        return probability
    clipped = min(max(probability, LOGIT_EPSILON), 1 - LOGIT_EPSILON)
    z = math.log(clipped / (1 - clipped)) + shift
    return 0.5 * (1 + math.tanh(z / 2))  # 1 / (1 + exp(−z))와 같은 값, z가 아주 작아도 exp가 넘치지 않음 (#355 리뷰)


def parse_label_shift(text: str) -> float:
    """COHORT_LABEL_SHIFT 값. 숫자가 아니거나 nan, inf면 DB를 건드리기 전에 멈춤.

    nan이면 확률이 NaN이 되어 정답이 전부 0으로 조용히 뽑힘 (#355 리뷰).
    """
    try:
        shift = float(text)
    except ValueError:
        raise SystemExit(f"COHORT_LABEL_SHIFT는 숫자여야 함: {text!r}") from None
    if not math.isfinite(shift):
        raise SystemExit(f"COHORT_LABEL_SHIFT는 유한한 숫자여야 함: {text!r}")
    return shift


def checkup_values(
    rng: random.Random, hypertension_risk: float, diabetes_risk: float, label_shift: float = 0.0
) -> dict[str, Any]:
    """설문 예측 확률대로 정답을 뽑아 그에 맞는 수치를 만듦 (정답 기준은 export_feedback과 같음: 130/80, 100·5.7).

    label_shift(기본 0)를 주면 확률을 로짓으로 옮겨서 뽑음: 정답을 일부러 v2 예측과 다르게 만든 시연용
    (재학습이 "그대로 쓰기" 말고 다른 후보를 고르는 길을 보여 줄 때). 난수를 더 쓰지 않아서 0이면 지금과 같음.
    """
    hypertension_risk = shifted_probability(hypertension_risk, label_shift)
    diabetes_risk = shifted_probability(diabetes_risk, label_shift)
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


def is_current_smoker(answers: dict[str, Any]) -> bool:
    return answers.get("smoking_current") in (1, 2)


def is_heavy_drinker(answers: dict[str, Any]) -> bool:
    return (answers.get("alcohol_frequency") or 0) >= 5


def has_family_history(answers: dict[str, Any]) -> bool:
    return any(value == 1 for key, value in answers.items() if key.endswith("_history"))


def clamp_probability(value: float) -> float:
    return min(max(value, MIN_PROBABILITY), MAX_PROBABILITY)


def consent_probability(answers: dict[str, Any]) -> float:
    """이탈 시나리오 가정: 모델 개선에 동의할 확률 (흡연만 감점, 음주는 검진 입력에서만)."""
    value = (
        BASE_CONSENT - SMOKER_PENALTY * is_current_smoker(answers) + FAMILY_HISTORY_BONUS * has_family_history(answers)
    )
    return clamp_probability(value)


def checkup_entry_probability(answers: dict[str, Any]) -> float:
    """이탈 시나리오 가정: 동의한 뒤 계속 써서 검진 수치까지 넣을 확률."""
    value = (
        BASE_CHECKUP_ENTRY
        - SMOKER_PENALTY * is_current_smoker(answers)
        - HEAVY_DRINKING_PENALTY * is_heavy_drinker(answers)
        + FAMILY_HISTORY_BONUS * has_family_history(answers)
    )
    return clamp_probability(value)


async def delete_cohort() -> int:
    """이전에 넣은 가상 사용자를 지움 (설문·검진·예측·동의는 CASCADE)."""
    return await User.filter(email__endswith=COHORT_DOMAIN).delete()


async def create_member(
    index: int, rng: random.Random, now: datetime, is_dropout_scenario: bool = False, label_shift: float = 0.0
) -> tuple[bool, dict[str, Any] | None]:
    """가상 사용자 한 명 → (모델 개선 동의 여부, 넣은 검진 수치 또는 None)."""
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

    answers = random_answers(rng, gender)
    survey = HealthProfileCreateRequest(kind=SurveyKind.ONBOARDING, survey_version=SURVEY_VERSION, **answers)
    created = await HealthProfileService().create(user, survey)
    if created["prediction_error"]:
        raise SystemExit(
            "모델 예측이 실패했어요. 모델 파일을 확인한 뒤 다시 돌려 주세요 (가상 사용자는 다시 돌리면 지우고 새로 만듦)."
        )
    surveyed_at = at_day(now, SURVEY_DAYS_AGO, 9)
    await HealthProfile.filter(id=created["health_profile"]["id"]).update(created_at=surveyed_at)
    await RiskPrediction.filter(user_id=user.id).update(created_at=surveyed_at)

    is_consented, is_entering_checkup = True, True
    if is_dropout_scenario:  # 옵션을 켰을 때만 난수를 더 써서 기본 무리는 그대로
        is_consented = rng.random() < consent_probability(answers)
        is_entering_checkup = rng.random() < checkup_entry_probability(answers)
    if not is_consented:
        await UserConsent.filter(user_id=user.id, agreement=Agreement.MODEL_IMPROVEMENT).update(is_agreed=False)
    if not (is_consented and is_entering_checkup):
        return is_consented, None  # 동의 안 했거나 떠나서 검진(정답)이 없음 → 쌍이 안 생김

    risks = model_risks(await RiskPrediction.filter(user_id=user.id, method=PredictionMethod.MODEL))
    values = checkup_values(rng, risks[Disease.HYPERTENSION], risks[Disease.DIABETES], label_shift)
    gap = rng.randint(0, MAX_CHECKUP_GAP_DAYS)
    last_row = await RiskPrediction.filter(user_id=user.id).order_by("-id").first()
    last_id = last_row.id if last_row else 0
    checkup = await CheckupRecordService().create(
        user, CheckupRecordCreateRequest(checked_on=(surveyed_at + timedelta(days=gap)).date(), **values)
    )
    checked_at = at_day(now, SURVEY_DAYS_AGO - gap, 19)
    await CheckupRecord.filter(id=checkup["checkup_record"]["id"]).update(created_at=checked_at)
    await RiskPrediction.filter(user_id=user.id, id__gt=last_id).update(created_at=checked_at)  # 검진으로 다시 한 예측
    return is_consented, values


async def seed_cohort(
    now: datetime, size: int, seed: int = RANDOM_SEED, is_dropout_scenario: bool = False, label_shift: float = 0.0
) -> CohortSummary:
    rng = random.Random(seed)
    await delete_cohort()
    members = [await create_member(index, rng, now, is_dropout_scenario, label_shift) for index in range(size)]
    checkups = [values for _, values in members if values is not None]
    return CohortSummary(
        users=size,
        consented=sum(is_consented for is_consented, _ in members),
        checkups=len(checkups),
        hypertension_positive=sum(v["systolic_bp"] >= 130 for v in checkups),
        diabetes_positive=sum(v.get("fasting_glucose", 0) >= 100 for v in checkups),
        diabetes_unlabeled=sum("fasting_glucose" not in v for v in checkups),
        note=f"{SHIFT_NOTE} (로짓 {label_shift:+g})" if label_shift else "",
    )


async def main() -> None:
    check_cohort_allowed(config.ENV)
    size = int(os.environ.get("COHORT_SIZE", DEFAULT_SIZE))
    is_dropout_scenario = os.environ.get("COHORT_DROPOUT") == "1"
    label_shift = parse_label_shift(os.environ.get("COHORT_LABEL_SHIFT", "0"))  # DB 연결 전에 확인
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        summary = await seed_cohort(
            datetime.now(KST), size, is_dropout_scenario=is_dropout_scenario, label_shift=label_shift
        )
    finally:
        await Tortoise.close_connections()
    logger.info("가상 사용자 무리 준비 완료: %s (다음: scripts.export_feedback으로 쌍 뽑기)", summary)


if __name__ == "__main__":
    asyncio.run(main())
