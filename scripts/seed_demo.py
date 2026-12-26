"""데모용 가상 사용자 시드 (12/30 데모데이 시나리오, REQ 시나리오 2 "고혈압 주의 → 습관 개선 → 추이 확인").

**가상 데이터만** 넣음 (실제 사람·국건영 원본 아님). ENV=prod 서버에서는 `ALLOW_DEMO_SEED=1`을 같이 줄 때만 실행함 (데모 서버용, 실수로 운영 DB에 넣지 않게).

실행 (레포 루트, MySQL이 떠 있고 aerich upgrade를 마친 상태):
    DEMO_PASSWORD='원하는 비밀번호' DB_HOST=localhost uv run --env-file envs/.local.env python -m scripts.seed_demo

- 같은 이메일의 데모 사용자가 있으면 지우고 다시 만듦 (몇 번 돌려도 결과가 같음). 지우기 전에 그 사람 식단 사진(R2)도 비움
- 비밀번호는 DEMO_PASSWORD 환경 변수로만 받음 (레포가 공개라 코드에 두지 않음, 없으면 멈춤)
- 설문·검진은 서비스(3-1·4-1)로 저장해서 실제 모델로 예측한 뒤, 저장 시각만 과거로 옮김
- 건강 기록은 4주치를 바로 넣음 (6-4 주간 기록은 API로는 이번 주·지난주만 저장돼서)
- 짝꿍 데모 계정(demo-buddy@example.com, 비밀번호 같음)과 짝꿍 관계, 둘이 함께하는 1:1 챌린지, 직접 만든 챌린지 (12/17)
- 식단은 음식(seed_foods)이 들어 있을 때만 지난 일주일 점심. 사진은 없어서 화면은 사진 자리만 그림
- 체크마다 실제 체크와 같은 규칙으로 물방울 보상 유형(SOLO, PAIR)을 넣음 → 워커가 10분 안에 다다음 날이 지난 체크의 물방울을 넣음 (api.md 8-16)
- 두 데모 계정에 물방울 500개를 더 넣음 (정원에서 비싼 펫까지 바로 사서 보여 줄 수 있게)
"""

import asyncio
import os
import random
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Final

from tortoise import Tortoise

from app.core import config
from app.core import default_logger as logger
from app.core.config import Env
from app.core.db.databases import TORTOISE_ORM
from app.core.validators.user_validators import validate_password
from app.dtos.auth import ConsentItem, SignUpRequest
from app.dtos.checkup_records import CheckupRecordCreateRequest
from app.dtos.health_profiles import HealthProfileCreateRequest
from app.models.challenge_checks import ChallengeCheck, RewardMode
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenge_templates import ChallengeCategory, ChallengeTemplate
from app.models.challenges import Challenge, ChallengeStatus
from app.models.checkup_records import CheckupRecord
from app.models.drop_transactions import DropSource
from app.models.foods import Food
from app.models.health_logs import HealthLog, HealthLogType
from app.models.health_profiles import HealthProfile, SurveyKind
from app.models.meals import Meal, MealStatus
from app.models.pairs import Pair, PairStatus
from app.models.risk_predictions import RiskPrediction
from app.models.user_consents import Agreement
from app.models.users import Gender, User
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.services import meal_storage
from app.services.auth import AuthService
from app.services.checkup_records import CheckupRecordService
from app.services.drop_reward_rules import reward_mode_of
from app.services.health_log_rules import KST, RULES
from app.services.health_profiles import HealthProfileService
from app.services.meal_feedback_rules import NUTRIENT_KEYS, nutrient_snapshot
from app.services.meals import json_numbers
from app.services.pairs import make_pair_key
from app.services.survey.questions import SURVEY_VERSION, WEEKLY_FIELDS
from scripts.seed_challenge_templates import seed_templates

DEMO_EMAIL: Final = "demo@example.com"  # 예약 도메인 (실제로 등록될 수 없는 주소)
BUDDY_EMAIL: Final = "demo-buddy@example.com"  # 짝꿍 데모 계정 (같은 비밀번호, 짝꿍 쪽 화면도 보여 줄 수 있게)
WEEKS: Final = 4
RANDOM_SEED: Final = 42
DEMO_DROPS: Final = 500  # 펫 전부(380)와 나무(20)를 다 하고도 미니게임에 쓸 것이 남는 수

# 52세 남성, 아버지 고혈압, 매일 흡연, 주 2~3회·한 번에 5~6잔 → 4주 동안 체중·술·담배를 줄임
ONBOARDING_ANSWERS: Final[dict[str, Any]] = {
    "height_cm": 172.0,
    "weight_kg": 84.0,
    "waist_cm": 94.0,
    "father_diabetes_history": 0,
    "mother_diabetes_history": 0,
    "sibling_diabetes_history": 0,
    "father_hypertension_history": 1,
    "mother_hypertension_history": 0,
    "sibling_hypertension_history": 0,
    "alcohol_ever": 2,
    "alcohol_frequency": 4,  # 주 2~3회
    "alcohol_amount": 3,  # 5~6잔
    "binge_frequency": 3,
    "smoking_lifetime": 2,
    "smoking_current": 1,  # 매일
    "cigarettes_per_day": 10,
    "heated_tobacco": 8,
    "liquid_ecig": 8,
    "is_hypertension_diagnosed": False,
    "is_diabetes_diagnosed": False,
    "is_pregnant": None,
}

# 주 1회 재설문 (며칠 전, 바뀐 답). 묻지 않는 문항은 직전 설문에서 복사됨 (3-1 WEEKLY)
WEEKLY_CHANGES: Final[list[tuple[int, dict[str, Any]]]] = [
    (21, {"weight_kg": 83.0, "alcohol_frequency": 4, "alcohol_amount": 2, "binge_frequency": 2}),
    (14, {"weight_kg": 81.8, "alcohol_frequency": 3, "alcohol_amount": 2, "binge_frequency": 1}),
    (7, {"weight_kg": 80.6, "alcohol_frequency": 3, "alcohol_amount": 2, "binge_frequency": 1, "smoking_current": 3}),
    (0, {"weight_kg": 79.5, "alcohol_frequency": 2, "alcohol_amount": 1, "binge_frequency": 1, "smoking_current": 3}),
]
ONBOARDING_DAYS_AGO: Final = 28
CHECKUP_DAYS_AGO: Final = 26
CHECKUP_VALUES: Final[dict[str, Any]] = {
    "systolic_bp": 136,
    "diastolic_bp": 86,
    "fasting_glucose": 104,  # 공복혈당장애(100~125) → 당뇨 기준표도 "주의" (설문 모델 높음과 같은 방향)
    "waist_cm": 94.0,
}


@dataclass(frozen=True)
class SeedSummary:
    user_id: int
    health_profiles: int
    risk_predictions: int
    health_logs: int
    challenges: int
    challenge_checks: int
    meals: int


def at_days_ago(now: datetime, days_ago: int, hour: int = 9) -> datetime:
    """며칠 전 그날 hour시 KST. 오늘(0)은 지금보다 늦지 않게."""
    moment = datetime.combine((now - timedelta(days=days_ago)).date(), time(hour), tzinfo=KST)
    return min(moment, now)


def weekly_request(changes: dict[str, Any], previous: dict[str, Any]) -> HealthProfileCreateRequest:
    """WEEKLY는 재설문 문항만 보냄. 담배를 끊으면 하루 개비 수는 건너뛰기라 안 보냄."""
    answers = {field: changes.get(field, previous.get(field)) for field in WEEKLY_FIELDS}
    if answers.get("smoking_current") == 3:
        answers["cigarettes_per_day"] = None
    return HealthProfileCreateRequest(kind=SurveyKind.WEEKLY, survey_version=SURVEY_VERSION, **answers)


async def move_new_rows(user: User, since_prediction_id: int, moment: datetime) -> None:
    """방금 만든 예측 행들의 시각을 과거로 (설문·검진 저장 시각과 같게)."""
    await RiskPrediction.filter(user_id=user.id, id__gt=since_prediction_id).update(created_at=moment)


async def last_prediction_id(user: User) -> int:
    row = await RiskPrediction.filter(user_id=user.id).order_by("-id").first()
    return row.id if row else 0


async def create_user(
    password: str,
    birthday: date,
    *,
    email: str = DEMO_EMAIL,
    nickname: str = "데모 사용자",
    gender: Gender = Gender.MALE,
) -> User:
    consents = [
        ConsentItem(agreement=agreement, is_agreed=True, version=config.TERMS_VERSION) for agreement in Agreement
    ]
    request = SignUpRequest(
        email=email,
        password=password,
        nickname=nickname,
        gender=gender,
        birthday=birthday,
        consents=consents,
    )
    return await AuthService().signup(request)


async def seed_surveys(user: User, now: datetime) -> None:
    """가입 설문 → 검진 → 재설문 4번. 저장할 때마다 시각을 과거로 옮김 (설문 순서 검사는 시각이 아닌 종류만 봄)."""
    surveys = HealthProfileService()
    before = await last_prediction_id(user)
    onboarding = HealthProfileCreateRequest(
        kind=SurveyKind.ONBOARDING, survey_version=SURVEY_VERSION, **ONBOARDING_ANSWERS
    )
    created = await surveys.create(user, onboarding)
    moment = at_days_ago(now, ONBOARDING_DAYS_AGO)
    await HealthProfile.filter(id=created["health_profile"]["id"]).update(created_at=moment)
    await move_new_rows(user, before, moment)

    before = await last_prediction_id(user)
    checkup_on = (now - timedelta(days=CHECKUP_DAYS_AGO)).date()
    checkup = await CheckupRecordService().create(
        user, CheckupRecordCreateRequest(checked_on=checkup_on, **CHECKUP_VALUES)
    )
    moment = at_days_ago(now, CHECKUP_DAYS_AGO, hour=19)
    await CheckupRecord.filter(id=checkup["checkup_record"]["id"]).update(created_at=moment)
    await move_new_rows(user, before, moment)

    previous = dict(ONBOARDING_ANSWERS)
    for days_ago, changes in WEEKLY_CHANGES:
        before = await last_prediction_id(user)
        created = await surveys.create(user, weekly_request(changes, previous))
        moment = at_days_ago(now, days_ago, hour=8)
        await HealthProfile.filter(id=created["health_profile"]["id"]).update(created_at=moment)
        await move_new_rows(user, before, moment)
        previous.update(changes)


def daily_logs(user: User, now: datetime, rng: random.Random) -> list[HealthLog]:
    """4주치 일일 기록: 걸음 수·혈압·혈당·체중이 조금씩 좋아짐 (가상 값, 약간의 흔들림)."""
    logs: list[HealthLog] = []
    glucose_rng = random.Random(RANDOM_SEED + 2)  # 혈당만 따로 : 기존 기록 값이 안 바뀌게
    days = WEEKS * 7
    for days_ago in range(days, -1, -1):
        progress = (days - days_ago) / days  # 0 → 1
        day = (now - timedelta(days=days_ago)).date()

        def at(hour: int, minute: int = 0, *, on_day: date = day) -> datetime:
            return min(datetime.combine(on_day, time(hour, minute), tzinfo=KST), now)

        steps = round(4200 + 4600 * progress + rng.randint(-900, 900))
        logs.append(make_log(user, HealthLogType.STEPS, steps, at(21)))
        logs.append(
            make_log(
                user, HealthLogType.CONDITION, rng.choices([0, 1, 2], weights=[2, 5, 3 + 4 * progress])[0], at(21, 5)
            )
        )
        if days_ago % 2 == 0:
            systolic = round(142 - 12 * progress + rng.randint(-3, 3))
            diastolic = round(92 - 8 * progress + rng.randint(-2, 2))
            logs.append(make_log(user, HealthLogType.BLOOD_PRESSURE, systolic, at(7, 30), value2=diastolic))
        # 공복 혈당은 혈압 안 재는 날 + 오늘 (12/15 운영 데모에 혈당이 없어 혈당 탭이 비었음)
        # 오늘도 넣어야 월요일에 시드해도 이번 주 기록이 있음 (#428 현영, CodeRabbit)
        if days_ago % 2 == 1 or days_ago == 0:
            glucose = round(118 - 14 * progress + glucose_rng.randint(-4, 4))
            logs.append(make_log(user, HealthLogType.BLOOD_GLUCOSE, glucose, at(7, 35)))
        if days_ago % 7 == 0:
            weight = round(84.0 - 4.5 * progress + rng.uniform(-0.2, 0.2), 1)
            logs.append(make_log(user, HealthLogType.WEIGHT, weight, at(7, 40)))
        if rng.random() < 0.4 - 0.25 * progress:
            logs.append(make_log(user, HealthLogType.ALCOHOL, rng.choice([2, 3, 4, 5]) - round(2 * progress), at(22)))
        if rng.random() < 0.2 + 0.4 * progress:
            logs.append(make_log(user, HealthLogType.EXERCISE, rng.choice([20, 30, 40]), at(19)))
    return logs


def weekly_logs(user: User, now: datetime) -> list[HealthLog]:
    """주간 기록 6종, 4주 (measured_at = 그 주 월요일 00:00 KST, 6-4)."""
    this_monday = now.date() - timedelta(days=now.weekday())
    logs: list[HealthLog] = []
    for week in range(WEEKS):
        monday = datetime.combine(this_monday - timedelta(days=7 * (WEEKS - 1 - week)), time.min, tzinfo=KST)
        logs += [
            make_log(user, HealthLogType.WALK_DAYS, 2 + week, monday),
            make_log(user, HealthLogType.STRENGTH_DAYS, min(week, 2), monday),
            make_log(user, HealthLogType.SITTING_HOURS, 9 - week, monday),
            make_log(user, HealthLogType.SLEEP, 6, monday, value2=7.5),
            make_log(user, HealthLogType.BREAKFAST, min(1 + week, 3), monday),
            make_log(user, HealthLogType.STRESS, max(2 - week // 2, 1), monday),
        ]
    return logs


def make_log(
    user: User, log_type: HealthLogType, value: float, measured_at: datetime, value2: float | None = None
) -> HealthLog:
    return HealthLog(
        user_id=user.id,
        log_type=log_type,
        value=Decimal(str(value)),
        value2=Decimal(str(value2)) if value2 is not None else None,
        unit=RULES[log_type].unit,
        measured_at=measured_at,
    )


async def delete_old_accounts() -> None:
    """옛 데모 계정을 지움. 행은 CASCADE로 같이 지워지지만 R2 식단 사진은 남아서, 먼저 그 사람 사진 폴더를 비움 (#508 지연 리뷰).

    사진 정리가 실패해도 시드는 계속 (경고만, 오류 문구는 저장소 주소가 섞일 수 있어 종류만 남김)
    """
    for user in await User.filter(email__in=[DEMO_EMAIL, BUDDY_EMAIL]).only("id"):
        try:
            await asyncio.to_thread(meal_storage.delete_user, user.id)
        except Exception as error:  # noqa: BLE001 - 사진 정리 때문에 데모 시드 전체가 멈추지 않게
            logger.warning("데모 계정 %s 식단 사진을 지우지 못했어요 (%s)", user.id, type(error).__name__)
    await User.filter(email__in=[DEMO_EMAIL, BUDDY_EMAIL]).delete()  # 관련 행은 CASCADE로 같이 지워짐


async def seed(now: datetime, password: str) -> SeedSummary:
    await delete_old_accounts()
    user = await create_user(password, birthday=date(now.year - 52, 3, 15))
    await seed_surveys(user, now)
    rng = random.Random(RANDOM_SEED)
    await HealthLog.bulk_create(daily_logs(user, now, rng) + weekly_logs(user, now))
    await seed_challenges(user, now)
    buddy = await create_user(
        password, birthday=date(now.year - 49, 7, 2), email=BUDDY_EMAIL, nickname="걷기 짝꿍", gender=Gender.FEMALE
    )
    await seed_pair_challenge(user, buddy, now)
    await seed_custom_challenge(user, now)
    meals = await seed_meals(user, now)
    for member in (user, buddy):
        # 완료 날짜가 없는 행이라 하루 5개 한도에 안 들어감. 가입 보상 수를 세는 확인 SQL과 섞이지 않게 SIGNUP으로 넣지 않음
        await DropTransactionRepository().add(
            user_id=member.id, source=DropSource.CHALLENGE, amount=DEMO_DROPS, idempotency_key="demo:drops"
        )
    return SeedSummary(
        user_id=user.id,
        health_profiles=await HealthProfile.filter(user_id=user.id).count(),
        risk_predictions=await RiskPrediction.filter(user_id=user.id).count(),
        health_logs=await HealthLog.filter(user_id=user.id).count(),
        challenges=await Challenge.filter(created_by_id=user.id).count(),
        challenge_checks=await ChallengeCheck.filter(user_id=user.id).count(),
        meals=meals,
    )


# 혼자 하는 챌린지의 보상 유형 (실제 체크와 같은 규칙, 8-8)
SOLO_MODE: Final = reward_mode_of(pair_id=None, other_joined_count=0)

# 페르소나(흡연·음주 잦음·아버지 고혈압)에 맞춘 기본 챌린지 2개: (템플릿, 시작 확률, 4주 뒤 확률)
# 하루마다 확률로 체크 → 처음엔 목표에 못 미치다가 점점 채움 (기록·관리 지수 추이와 같은 "4주 동안 좋아짐")
DEMO_CHALLENGES: Final = (
    (ChallengeCategory.WALK, 0.25, 0.75),
    (ChallengeCategory.LESS_ALCOHOL, 0.30, 0.80),
)


async def seed_challenges(user: User, now: datetime) -> None:
    """기본 템플릿 7종을 넣고(이미 있으면 그대로), 데모 사용자 SOLO 챌린지 2개 + 4주치 체크."""
    await seed_templates()
    today = now.date()
    starts_on = today - timedelta(days=ONBOARDING_DAYS_AGO)
    rng = random.Random(RANDOM_SEED + 1)  # 건강 기록 값이 바뀌지 않게 따로
    checks: list[ChallengeCheck] = []
    for category, start_rate, end_rate in DEMO_CHALLENGES:
        template = await ChallengeTemplate.get(category=category)
        challenge = await Challenge.create(
            created_by=user,
            challenge_template=template,
            title=template.title,
            times_per_week=template.default_times_per_week,
            starts_on=starts_on,
            status=ChallengeStatus.ACTIVE,
        )
        await ChallengeParticipant.create(
            challenge=challenge,
            user=user,
            status=ParticipantStatus.JOINED,
            joined_at=at_days_ago(now, ONBOARDING_DAYS_AGO),
        )
        for days_ago in range(ONBOARDING_DAYS_AGO, -1, -1):
            progress = (ONBOARDING_DAYS_AGO - days_ago) / ONBOARDING_DAYS_AGO
            if rng.random() < start_rate + (end_rate - start_rate) * progress:
                checks.append(
                    ChallengeCheck(
                        challenge=challenge,
                        user=user,
                        checked_on=today - timedelta(days=days_ago),
                        reward_mode=SOLO_MODE,
                    )
                )
    await ChallengeCheck.bulk_create(checks)


# 짝꿍과 함께하는 1:1 챌린지 (데모데이 핵심 "짝꿍과 함께", 12/17). 2주 전에 짝꿍을 맺고 바로 시작
PAIR_DAYS_AGO: Final = 14
PAIR_CHALLENGE: Final = (ChallengeCategory.WATER, 0.55, 0.70)  # (템플릿, 데모 사용자 체크 확률, 짝꿍 체크 확률)
# 템플릿 없이 이름을 써서 만든 챌린지 (#475 직접 만들기). 몸에 해로운 목표가 아닌 것
CUSTOM_CHALLENGE: Final = ("점심 먹고 계단 오르기", 3, 10, 0.5)  # (이름, 주 목표, 며칠 전 시작, 체크 확률)


def add_checks(
    challenge: Challenge,
    user: User,
    today: date,
    days: int,
    rate: float,
    rng: random.Random,
    reward_mode: RewardMode = SOLO_MODE,
) -> list[ChallengeCheck]:
    """days일 전 ~ 오늘, 하루마다 rate 확률로 체크."""
    return [
        ChallengeCheck(
            challenge=challenge, user=user, checked_on=today - timedelta(days=days_ago), reward_mode=reward_mode
        )
        for days_ago in range(days, -1, -1)
        if rng.random() < rate
    ]


async def seed_pair_challenge(user: User, buddy: User, now: datetime) -> None:
    """데모 사용자가 초대하고 짝꿍이 수락한 관계 + 둘 다 참여 중인 1:1 챌린지 (함께 채운 칸 8-11이 보이게)."""
    accepted_at = at_days_ago(now, PAIR_DAYS_AGO, hour=20)
    pair = await Pair.create(
        requester=user,
        partner=buddy,
        invite_code=secrets.token_urlsafe(16),  # 이미 수락한 초대라 다시 쓰이지 않음
        pair_key=make_pair_key(user.id, buddy.id),
        status=PairStatus.ACCEPTED,
        accepted_at=accepted_at,
    )
    await Pair.filter(id=pair.id).update(created_at=accepted_at - timedelta(hours=1))
    category, user_rate, buddy_rate = PAIR_CHALLENGE
    template = await ChallengeTemplate.get(category=category)
    challenge = await Challenge.create(
        created_by=user,
        challenge_template=template,
        pair=pair,
        title=template.title,
        times_per_week=template.default_times_per_week,
        starts_on=now.date() - timedelta(days=PAIR_DAYS_AGO),
        status=ChallengeStatus.ACTIVE,
    )
    rng = random.Random(RANDOM_SEED + 2)  # 다른 시드 값이 바뀌지 않게 따로
    checks: list[ChallengeCheck] = []
    for member, rate in ((user, user_rate), (buddy, buddy_rate)):
        await ChallengeParticipant.create(
            challenge=challenge, user=member, status=ParticipantStatus.JOINED, joined_at=accepted_at
        )
        # 둘 다 처음부터 참여 중이라 서로가 나 말고 JOINED 1명
        mode = reward_mode_of(pair_id=pair.id, other_joined_count=1)
        checks += add_checks(challenge, member, now.date(), PAIR_DAYS_AGO, rate, rng, mode)
    await ChallengeCheck.bulk_create(checks)


async def seed_custom_challenge(user: User, now: datetime) -> None:
    title, times_per_week, days_ago, rate = CUSTOM_CHALLENGE
    challenge = await Challenge.create(
        created_by=user,
        challenge_template=None,
        title=title,
        times_per_week=times_per_week,
        starts_on=now.date() - timedelta(days=days_ago),
        status=ChallengeStatus.ACTIVE,
    )
    await ChallengeParticipant.create(
        challenge=challenge, user=user, status=ParticipantStatus.JOINED, joined_at=at_days_ago(now, days_ago)
    )
    rng = random.Random(RANDOM_SEED + 3)
    await ChallengeCheck.bulk_create(add_checks(challenge, user, now.date(), days_ago, rate, rng))


# 지난 일주일 점심 (6일 전 → 오늘). 국물 음식에서 점점 덜 짠 음식으로 (혈압 주의 페르소나, 기록 탭 나트륨·당류 카드와 챗봇 나트륨 질문용)
DEMO_MEAL_FOODS: Final = ("김치찌개", "짬뽕", "순두부찌개", "칼국수", "된장찌개", "콩나물국", "잔치국수")
MEAL_MODEL_VERSION: Final = "food-cls-v3"  # 워커 MODEL_VERSION과 같게 (테스트가 확인)


async def seed_meals(user: User, now: datetime) -> int:
    """음식 표(foods)에 있는 것만 넣고 넣은 수를 돌려줌. 사진 키는 비워 둠 (화면은 사진 자리, 실제 사진 저장소에 안 닿게)."""
    foods = {food.model_label: food for food in await Food.filter(model_label__in=list(DEMO_MEAL_FOODS))}
    if len(foods) < len(DEMO_MEAL_FOODS):
        logger.warning(
            "데모 식단: 음식 표에 없는 음식 %d개는 건너뜀 (seed_foods 먼저)", len(DEMO_MEAL_FOODS) - len(foods)
        )
    meals = []
    for days_ago, label in zip(range(len(DEMO_MEAL_FOODS) - 1, -1, -1), DEMO_MEAL_FOODS, strict=True):
        food = foods.get(label)
        if food is None:
            continue
        portion = Decimal("1.0")
        snapshot = nutrient_snapshot({key: getattr(food, key) for key in NUTRIENT_KEYS}, portion)
        meals.append(
            Meal(
                user=user,
                food=food,
                image_url="",
                eaten_at=at_days_ago(now, days_ago, hour=12),
                status=MealStatus.COMPLETED,
                model_version=MEAL_MODEL_VERSION,
                candidates=[{"food_id": food.id, "score": 0.9}],
                portion=portion,
                nutrients=json_numbers(snapshot),
            )
        )
    await Meal.bulk_create(meals)
    return len(meals)


def check_seed_allowed(env: Env) -> None:
    if env == Env.PROD and os.environ.get("ALLOW_DEMO_SEED") != "1":
        raise SystemExit("ENV=prod에서는 ALLOW_DEMO_SEED=1을 같이 줄 때만 데모 시드를 넣어요.")


def read_demo_password() -> str:
    password = os.environ.get("DEMO_PASSWORD")
    if not password:
        raise SystemExit("DEMO_PASSWORD 환경 변수가 없어요. 데모 계정 비밀번호를 정해서 같이 넘겨 주세요.")
    # seed()가 옛 데모 계정부터 지우므로 DB에 닿기 전에 가입 규칙을 확인함 (에러에 비밀번호 값이 찍히지 않게)
    try:
        validate_password(password)
    except ValueError as error:
        raise SystemExit(f"DEMO_PASSWORD가 가입 규칙에 안 맞아요: {error}") from None
    return password


async def main() -> None:
    check_seed_allowed(config.ENV)
    password = read_demo_password()
    await Tortoise.init(config=TORTOISE_ORM)
    try:
        summary = await seed(datetime.now(KST), password)
    finally:
        await Tortoise.close_connections()
    logger.info(
        "데모 사용자 %s 준비 완료 (짝꿍 %s): 설문 %d개, 예측 %d행, 건강 기록 %d행, 챌린지 %d개(체크 %d번), 식단 %d끼",
        DEMO_EMAIL,
        BUDDY_EMAIL,
        summary.health_profiles,
        summary.risk_predictions,
        summary.health_logs,
        summary.challenges,
        summary.challenge_checks,
        summary.meals,
    )


if __name__ == "__main__":
    asyncio.run(main())
