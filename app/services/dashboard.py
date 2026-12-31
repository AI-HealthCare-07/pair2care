"""7장 대시보드 서비스 (api.md 7-1~7-3, S-18·S-12)."""

from datetime import date, datetime, time, timedelta
from typing import Any, Final

from app.models.challenge_participants import ChallengeParticipant
from app.models.challenges import Challenge
from app.models.health_logs import HealthLog, HealthLogType
from app.models.health_profiles import HealthProfile, SurveyKind
from app.models.risk_predictions import Disease, PredictionMethod, RiskPrediction
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.health_log_repository import HealthLogRepository
from app.repositories.health_profile_repository import HealthProfileRepository
from app.repositories.meal_summary_repository import MealSummaryRepository
from app.repositories.risk_prediction_repository import RiskPredictionRepository
from app.services.challenges import is_deciding
from app.services.dashboard_rules import (
    DISEASE_ORDER,
    bucket_logs,
    build_risk_trend,
    choose_priority_disease,
    is_newer,
    monday_of,
    summarize_challenges,
    summarize_exercise_kcal,
    summarize_week_logs,
    summarize_week_meals,
    was_running_in_week,
)
from app.services.exercise_weights import weights_by_log_id
from app.services.health_log_rules import KST, RULES, estimated_kcal, kst_day_range, unprocessable
from app.services.prediction.service import explain_of
from app.services.record_review_rules import week_comparison

UNKNOWN_TYPE_DETAIL: Final = "알 수 없는 기록 종류예요."
WEEKLY_TYPE_DETAIL: Final = "주간 기록은 주간 기록 API로 조회해 주세요."
DATE_ORDER_DETAIL: Final = "시작 날짜가 끝 날짜보다 늦어요."
TOO_LONG_DETAIL: Final = "한 번에 366일까지 조회할 수 있어요."
TOO_MANY_DETAIL: Final = "기록이 너무 많아요. 기간을 줄이거나 day나 week로 묶어 주세요."
NOT_MONDAY_DETAIL: Final = "week_start는 그 주 월요일 날짜로 보내 주세요."

MAX_RANGE_DAYS: Final = 366
MAX_RAW_POINTS: Final = 1000  # raw는 6-2와 같은 한도
MAX_BUCKET_ROWS: Final = 20000  # 묶을 때는 점이 줄어서 넉넉히 (하루 50번 × 366일 정도)
WEEKLY_TYPES: Final = [log_type for log_type, rule in RULES.items() if rule.is_weekly]


def logs_with_comparison(
    week_logs: list[HealthLog],
    last_week_logs: list[HealthLog],
    week_start: date,
    today: date,
    kcal_by_log_id: dict[int, int | None],
) -> dict[str, dict[str, Any]]:
    """7-3 logs : 종류별 요약 + vs_last_week (두 주 모두 기록한 값만, 없으면 null. 컨디션은 늘 null).

    운동에만 칼로리 합을 붙임. summarize_week_logs·week_comparison은 챗봇 기록 Tool과 같이 써서 칼로리를 넣지 않음
    (챗봇과 연결하지 않음, 6-0-1). 지난주 비교도 운동 시간 total만
    """
    logs = summarize_week_logs(week_logs)
    comparison = week_comparison(week_logs, last_week_logs, week_start, today)
    if HealthLogType.EXERCISE.value in logs:
        logs[HealthLogType.EXERCISE.value].update(summarize_exercise_kcal(list(kcal_by_log_id.values())))
    return {kind: {**item, "vs_last_week": comparison.get(kind)} for kind, item in logs.items()}


class DashboardService:
    def __init__(self) -> None:
        self.prediction_repo = RiskPredictionRepository()
        self.profile_repo = HealthProfileRepository()
        self.log_repo = HealthLogRepository()
        self.challenge_repo = ChallengeRepository()
        self.meal_repo = MealSummaryRepository()

    async def risk_trend(self, user: User, weeks: int) -> dict[str, Any]:
        """7-1. 최근 N주(이번 주 포함), 질환별 주마다 마지막 MODEL 예측 1개."""
        start_monday = monday_of(today_kst()) - timedelta(weeks=weeks - 1)
        rows = await self.prediction_repo.list_since(user.id, at_midnight(start_monday))
        managed = managed_diseases(await self.profile_repo.get_latest(user.id))
        kinds = await self.profile_repo.kinds_by_id(
            user.id, {row.health_profile_id for row in rows if row.health_profile_id}
        )
        return {"series": build_risk_trend(rows, managed, kinds, health_age_of=lambda row: explain_of(row).health_age)}

    async def logs(self, user: User, raw_type: str, start_on: date, end_on: date, bucket: str) -> dict[str, Any]:
        """7-2. 집에서 잰 값(health_logs)만, 검진 수치는 섞지 않음. bucket raw·day·week."""
        log_type = parse_daily_type(raw_type)
        if start_on > end_on:
            raise unprocessable(DATE_ORDER_DETAIL)
        if (end_on - start_on).days + 1 > MAX_RANGE_DAYS:
            raise unprocessable(TOO_LONG_DETAIL)
        start, _ = kst_day_range(start_on)
        _, end = kst_day_range(end_on)
        limit = MAX_RAW_POINTS if bucket == "raw" else MAX_BUCKET_ROWS
        rows = await self.log_repo.list_in_range(user.id, [log_type], start, end, limit + 1)
        if len(rows) > limit:
            raise unprocessable(TOO_MANY_DETAIL)
        return {
            "log_type": log_type.value,
            "unit": RULES[log_type].unit,
            "bucket": bucket,
            "points": bucket_logs(rows, log_type, bucket),
        }

    async def summary(self, user: User, week_start: date | None) -> dict[str, Any]:
        """7-3. 대시보드 첫 화면 한 번에. week_start 생략 시 이번 주."""
        if week_start is None:
            week_start = monday_of(today_kst())
        if week_start.weekday() != 0:
            raise unprocessable(NOT_MONDAY_DETAIL)

        profile = await self.profile_repo.get_latest(user.id)
        managed = managed_diseases(profile)
        latest_rows = await self.latest_model_rows(profile)

        week_from = at_midnight(week_start)
        week_logs = await self.log_repo.list_in_range(
            user.id, list(HealthLogType), week_from, week_from + timedelta(days=7), MAX_BUCKET_ROWS
        )
        # M07 "지난주보다" (12/15 지연): 챗봇 기록 Tool과 같은 함수로 그 전 주와 비교
        last_week_logs = await self.log_repo.list_in_range(
            user.id, list(HealthLogType), week_from - timedelta(days=7), week_from, MAX_BUCKET_ROWS
        )
        weekly_rows = await self.log_repo.list_at(user.id, WEEKLY_TYPES, week_from)
        # 운동 칼로리: 6-2 목록과 같은 체중·계산 → 목록 숫자를 더한 값과 요약이 같음 (12/28 지연)
        weights = await weights_by_log_id(user.id, week_logs)
        kcal_by_log_id = {
            row.id: estimated_kcal(row.intensity, weights.get(row.id), row.value)
            for row in week_logs
            if row.log_type == HealthLogType.EXERCISE
        }
        priority = choose_priority_disease(latest_rows, managed)

        return {
            "week_start": week_start.isoformat(),
            "priority_disease": priority.value if priority else None,
            "latest_risk": [
                {
                    "disease": row.disease.value,
                    "score": row.score,
                    "level": row.level.value,
                    "created_at": row.created_at.astimezone(KST).isoformat(),
                }
                for row in latest_rows
            ],
            "managed_diseases": [disease.value for disease in managed],
            "logs": logs_with_comparison(week_logs, last_week_logs, week_start, today_kst(), kcal_by_log_id),
            "weekly_record_done": bool(weekly_rows),
            # 그 주(월~일)에 가입 설문·주간 재설문을 했는지 → S-11 진입 카드 "이번 주 설문 완료" (12/1 현지 질문)
            # EDIT(정보 수정)는 빼고 12-3 재설문 알림 기준(ONBOARDING·WEEKLY)과 같게
            "weekly_survey_done": await self.profile_repo.has_kind_in_range(
                user.id, [SurveyKind.ONBOARDING, SurveyKind.WEEKLY], week_from, week_from + timedelta(days=7)
            ),
            "challenge": await self.week_challenge(user.id, week_start),
            # 식단 영양 요약 (REQ-DASH-004, #197 식단 테이블 뒤 12/2): 기록한 날의 하루 합계 평균, 없으면 null
            "meal": summarize_week_meals(
                await self.meal_repo.list_chosen_nutrients(user.id, week_from, week_from + timedelta(days=7))
            ),
        }

    async def week_challenge(self, user_id: int, week_start: date) -> dict[str, Any] | None:
        """그 주에 진행 중이던 내 JOINED 챌린지들의 그 주 달성 (개인 목표가 있으면 그걸, 없으면 챌린지 목표).

        종료일이 그 주 월요일보다 앞인 챌린지는 뺌 (api.md 7-3 · 8-9, #354). 8-8 end의 ended_at이 생기면 그 날짜를 먼저 봄
        """
        joined = [
            (challenge, membership)
            for challenge, membership in await self.challenge_repo.list_active_joined(user_id)
            if was_running_in_week(challenge.ends_on, week_start)
        ]
        joined = await self.without_deciding(user_id, joined)
        if not joined:
            return None
        dates = await self.challenge_repo.checked_dates_by_challenge(
            user_id, [challenge.id for challenge, _ in joined], week_start
        )
        goals = [
            (membership.times_per_week or challenge.times_per_week, dates.get(challenge.id, []))
            for challenge, membership in joined
        ]
        return summarize_challenges(goals, week_start)

    async def without_deciding(
        self, user_id: int, joined: list[tuple[Challenge, ChallengeParticipant]]
    ) -> list[tuple[Challenge, ChallengeParticipant]]:
        """짝꿍이 나가 "종료 / 혼자 계속"을 고르는 중(8-8 decision_required)인 1:1은 고르기 전까지 뺌 (api.md 7-3, 12/16 확정).

        새 체크가 막혀서 넣으면 그동안 달성률이 떨어져 보임. 지금 상태로 보니 어느 주를 봐도 뺌 (고르고 나면 다시 들어감).
        1:1이 없으면 더 읽지 않음, 있으면 참여 상태와 짝꿍 상태를 한 번씩 (챌린지 수와 상관없이)
        """
        pair_challenges = [challenge for challenge, _ in joined if challenge.pair_id is not None]
        if not pair_challenges:
            return joined
        participants = await self.challenge_repo.list_participants_by_challenge([c.id for c in pair_challenges])
        pair_statuses = await self.challenge_repo.get_pair_statuses(
            sorted({c.pair_id for c in pair_challenges if c.pair_id is not None})
        )
        today = today_kst()
        return [
            (challenge, membership)
            for challenge, membership in joined
            if challenge.pair_id is None
            or not is_deciding(
                challenge,
                user_id,
                {participant.user_id: participant.status for participant in participants[challenge.id]},
                pair_statuses,
                today,
            )
        ]

    async def latest_model_rows(self, profile: HealthProfile | None) -> list[RiskPrediction]:
        """최근 설문에 연결된 질환별 최신 MODEL 행 (5-2와 같은 기준), 당뇨 → 고혈압 순서."""
        if profile is None:
            return []
        latest: dict[Disease, RiskPrediction] = {}
        for row in await self.prediction_repo.list_for_profile(profile.id):
            if row.method != PredictionMethod.MODEL:
                continue
            current = latest.get(row.disease)
            if current is None or is_newer(row, current):
                latest[row.disease] = row
        return [latest[disease] for disease in DISEASE_ORDER if disease in latest]


def today_kst() -> date:
    return datetime.now(KST).date()


def at_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=KST)


def managed_diseases(profile: HealthProfile | None) -> list[Disease]:
    """최근 설문에서 진단 "예"인 질환 (관리 중 카드)."""
    if profile is None:
        return []
    diagnosed = {
        Disease.DIABETES: profile.is_diabetes_diagnosed,
        Disease.HYPERTENSION: profile.is_hypertension_diagnosed,
    }
    return [disease for disease in DISEASE_ORDER if diagnosed[disease]]


def parse_daily_type(raw: str) -> HealthLogType:
    try:
        log_type = HealthLogType(raw.strip())
    except ValueError:
        raise unprocessable(UNKNOWN_TYPE_DETAIL) from None
    if RULES[log_type].is_weekly:
        raise unprocessable(WEEKLY_TYPE_DETAIL)
    return log_type
