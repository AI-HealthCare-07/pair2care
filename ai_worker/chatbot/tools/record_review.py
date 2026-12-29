"""기록 돌아보기 Tool (최현영). 이번 주나 지난주 하루 기록 7종을 요약하고 그 전 주와 비교함.

숫자와 판정은 app/services/record_review_rules.py가 7-3 대시보드와 같은 요약 함수(summarize_week_logs)로 만들고,
여기서는 기간을 정해 조회하고 감싸기만 함.
넘기는 것 = 기간, 주 날짜 문장, 종류별 횟수(날 수)와 평균·합계, 혈압 180/120 이상 횟수(혈압일 때만),
            혈당 300 이상·70 미만 횟수(혈당일 때만), 그 기준값 문장(alert_rules, 숫자 대조용), 기록 빠진 날("12월 3일"), 그 전 주 대비 차이와 방향(이번 주면 같은 요일까지),
            혈당 안내 문장(기록 화면 #349와 같음)
안 넘기는 것 = 메모(자유 입력, IN-5), 하나하나의 기록 값과 시각, 주간 기록 6종, 위험도, 챌린지
"""

from datetime import date, datetime, time, timedelta
from typing import ClassVar, Final, Literal

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult
from app.models.health_logs import HealthLog, HealthLogType
from app.repositories.health_log_repository import HealthLogRepository
from app.services.challenge_chat_rules import week_start_of
from app.services.dashboard import MAX_BUCKET_ROWS
from app.services.health_log_rules import KST
from app.services.prediction.display_text import INDEX_NAME
from app.services.record_review_rules import DAILY_LOG_TYPES, DailyLogType, record_review_fallback, review_facts

# 7-3 요약 카드와 같은 상한 → 대시보드와 챗봇 숫자가 언제나 같음 (#357 CodeRabbit). 한 주 2만 개(하루 2,800개)는 손으로 넣을 수 없는 양
WEEK_ROW_LIMIT: Final = MAX_BUCKET_ROWS


class RecordReviewArgs(ToolArgs):
    # 사용자는 ctx에서 받음 (IN-4). 날짜를 직접 고르는 인자는 없음 (이번 주, 지난주만)
    period: Literal["this_week", "last_week"] = "this_week"
    log_type: DailyLogType | None = None


def at_midnight(day: date) -> datetime:
    return datetime.combine(day, time(), KST)


async def logs_of_week(user_id: int, kinds: list[HealthLogType], week_start: date) -> list[HealthLog]:
    start = at_midnight(week_start)
    return await HealthLogRepository().list_in_range(user_id, kinds, start, start + timedelta(days=7), WEEK_ROW_LIMIT)


class RecordReviewTool:
    name: ClassVar[str] = "record_review"
    description: ClassVar[str] = (
        "이번 주나 지난주 건강 기록(혈압, 혈당, 걸음 수, 체중, 음주, 운동, 컨디션)을 요약하고 그 전 주와 비교해요. "
        "예 : '지난주 혈압 어땠어?', '이번 주 많이 걸었어?' "
        f"{INDEX_NAME}(위험도)나 건강 나이는 risk_explain, 챌린지 달성률은 challenge_progress, 식단은 meal_record, "
        "설문에 답한 키, 몸무게는 survey_answers로 가요. "
        "records : 종류별 횟수(count)나 기록한 날 수(days_logged)와 평균(avg), 음주·운동은 합계(total), "
        "컨디션은 좋음·보통·나쁨 날 수. "
        "vs_last_week : 그 전 주 대비, direction UP 늘어남, DOWN 줄어듦, SAME 같음, difference는 차이(부호 없음). "
        "이번 주는 그 전 주도 같은 요일까지만 비교해요(vs_last_week_range, 부르는 이름은 compare_name). "
        "'지난주보다 좋아졌어?'처럼 좋고 나쁨을 물어도 이 도구로 방향과 차이만 알려 주고, 좋아졌다, 나빠졌다는 말하지 않아요. "
        "severe_bp_count : 180/120 이상으로 잰 횟수, glucose_high_count : 혈당 300 이상 횟수, "
        "glucose_low_count : 혈당 70 미만 횟수. "
        "혈압은 1번 이상이면 다시 재 보고 비슷하면 진료를 권하고, 혈당은 glucose_guide 문장을 그대로 안내해요. "
        "기준값을 말할 땐 alert_rules 문장을 그대로 써요. "
        "'고혈압 기준', '당뇨 기준'처럼 진단 기준을 물으면 이 도구를 고르지 않아요(이번 주 기록 요약은 기준 답이 아님, 기준표는 health_criteria). "
        "missing_dates : 그 주 어제까지 기록이 없는 날 (오늘은 안 셈), "
        "not_logged_today : 오늘 아직 기록 전인 종류 (빠진 날이 아님)"
    )
    args_model: ClassVar[type[ToolArgs]] = RecordReviewArgs
    # 지난주 대비는 방향만 넘김. 좋고 나쁨은 서버가 정하지 않아서 이 Tool 답에서만 막음
    forbidden_phrases: ClassVar[tuple[str, ...]] = ("좋아졌", "나빠졌", "개선됐", "악화")

    async def run(self, ctx: ToolContext, args: RecordReviewArgs) -> ToolResult:
        kinds = [HealthLogType(kind) for kind in ((args.log_type,) if args.log_type else DAILY_LOG_TYPES)]
        week_start = week_start_of(ctx.today, args.period)
        rows = await logs_of_week(ctx.user_id, kinds, week_start)
        last_rows = await logs_of_week(ctx.user_id, kinds, week_start - timedelta(days=7)) if rows else []
        result = review_facts(rows, last_rows, week_start, ctx.today, args.period, args.log_type)
        return ToolResult(self.name, result.status, result.facts, result.reason)

    def fallback_text(self, result: ToolResult) -> str:
        return record_review_fallback(result)


TOOLS[RecordReviewTool.name] = RecordReviewTool()
