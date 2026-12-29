"""기록 돌아보기 Tool (ai_worker/chatbot/tools/record_review.py). DB 없이 저장소를 바꿔치기해서 확인함.

숫자 규칙은 app/tests/test_record_review_rules.py에서 봄.
여기서는 인자 검증, 저장소 호출(ctx 값과 KST 자정 기준 기간만), no_data 갈림, ToolResult 모양, 등록만 봄.
"""

import re
import subprocess
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from ai_worker.chatbot.answer_check import forbidden_hits
from ai_worker.chatbot.tool_base import ToolContext, ToolResult
from ai_worker.chatbot.tools.record_review import RecordReviewArgs, RecordReviewTool
from app.models.health_logs import HealthLog, HealthLogType
from app.services.dashboard import MAX_BUCKET_ROWS
from app.services.health_log_rules import KST
from app.services.record_review_rules import ALERT_MEANING, DAILY_LOG_TYPES

MODULE = "ai_worker.chatbot.tools.record_review"
CTX = ToolContext(user_id=7, today=date(2026, 12, 9), now=datetime(2026, 12, 9, 13, 0, tzinfo=KST))


def log(log_type: HealthLogType, when: datetime, value: str, value2: str | None = None) -> HealthLog:
    return HealthLog(
        id=1,
        user_id=CTX.user_id,
        log_type=log_type,
        value=Decimal(value),
        value2=Decimal(value2) if value2 else None,
        memo="비밀 메모",
        measured_at=when,
        created_at=when,
    )


class RecordReviewToolTests(IsolatedAsyncioTestCase):
    def repo(self, this_week: list[HealthLog], last_week: list[HealthLog]) -> AsyncMock:
        list_in_range = AsyncMock(side_effect=[this_week, last_week])
        item = patch(f"{MODULE}.HealthLogRepository.list_in_range", list_in_range)
        item.start()
        self.addCleanup(item.stop)
        return list_in_range

    async def test_this_week_reads_ctx_user_from_kst_monday_midnight(self) -> None:
        list_in_range = self.repo(
            [log(HealthLogType.STEPS, datetime(2026, 12, 7, 9, tzinfo=KST), "6000")],
            [log(HealthLogType.STEPS, datetime(2026, 11, 30, 9, tzinfo=KST), "5000")],
        )

        result = await RecordReviewTool().run(CTX, RecordReviewArgs())

        this_call, last_call = list_in_range.await_args_list
        user_id, kinds, start, end, limit = this_call.args
        assert limit == MAX_BUCKET_ROWS  # 7-3 요약 카드와 같은 상한 → 대시보드와 숫자가 같음
        assert (user_id, start, end) == (
            7,
            datetime(2026, 12, 7, tzinfo=KST),
            datetime(2026, 12, 14, tzinfo=KST),
        )
        assert set(kinds) == {HealthLogType(kind) for kind in DAILY_LOG_TYPES}
        assert last_call.args[2:4] == (datetime(2026, 11, 30, tzinfo=KST), datetime(2026, 12, 7, tzinfo=KST))
        assert result.tool == "record_review" and result.status == "ok"
        assert result.facts["records"] == {"STEPS": {"days_logged": 1, "avg": 6000.0}}
        assert result.facts["missing_dates"] == {"STEPS": ["12월 8일"]}  # 오늘(9일)은 안 셈
        assert result.facts["not_logged_today"] == ["STEPS"]
        assert result.facts["vs_last_week"] == {"STEPS": {"average": {"direction": "UP", "difference": 1000.0}}}
        assert "비밀 메모" not in str(result.facts)  # IN-5 메모 제외

    async def test_last_week_and_selected_type_read_only_that_type(self) -> None:
        list_in_range = self.repo(
            [log(HealthLogType.BLOOD_PRESSURE, datetime(2026, 12, 1, 8, tzinfo=KST), "185", "95")], []
        )

        result = await RecordReviewTool().run(CTX, RecordReviewArgs(period="last_week", log_type="BLOOD_PRESSURE"))

        this_call, _ = list_in_range.await_args_list
        assert this_call.args[1] == [HealthLogType.BLOOD_PRESSURE]
        assert this_call.args[2] == datetime(2026, 11, 30, tzinfo=KST)
        assert result.facts["severe_bp_count"] == 1
        assert result.facts["week"] == "11월 30일 ~ 12월 6일"

    async def test_no_record_is_no_data_without_reading_last_week(self) -> None:
        list_in_range = self.repo([], [])
        tool = RecordReviewTool()

        result = await tool.run(CTX, RecordReviewArgs(log_type="WEIGHT"))

        assert list_in_range.await_count == 1
        assert result == ToolResult(
            "record_review",
            "no_data",
            {
                "period": "this_week",
                "week": "12월 7일 ~ 12월 13일",
                "date_info": {
                    "today": "12월 9일 수요일",
                    "days_passed": "이번 주 3일째 (12월 7일 ~ 12월 9일)",
                    "not_yet": "12월 10일 ~ 12월 13일",
                },
                "log_type": "WEIGHT",
            },
            "NO_RECORD",
        )
        assert tool.fallback_text(result) == (
            "이번 주(12월 7일 ~ 12월 13일)에는 체중 기록이 없어요. 기록 탭에서 남겨 볼 수 있어요."
        )


@pytest.mark.parametrize(
    "raw",
    [
        {"period": "next_week"},
        {"log_type": "WALK_DAYS"},  # 주간 기록은 이 Tool에서 안 다룸
        {"log_type": "steps"},
        {"user_id": 3},  # 다른 사람 기록을 인자로 고를 수 없음 (IN-4)
        {"week_start": "2026-11-30"},
    ],
)
def test_args_reject_values_outside_allow_list(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        RecordReviewArgs.model_validate(raw)


def test_tool_shape() -> None:
    tool = RecordReviewTool()

    assert tool.name == "record_review"
    assert tool.args_model is RecordReviewArgs
    for phrase in ("challenge_progress", "risk_explain", "meal_record", "severe_bp_count", "missing_dates", "UP"):
        assert phrase in tool.description


def test_description_takes_better_or_worse_questions() -> None:
    # 12/15 운영 확인: "지난주보다 혈압 좋아졌어?"에 도구를 안 골라 도움말 답이 나옴.
    # 좋고 나쁨을 물어도 이 Tool이 받아서 방향과 차이로 답한다고 적어 둠 (좋아졌다는 말은 여전히 금지어)
    description = RecordReviewTool().description

    assert "좋아졌어?" in description
    assert "방향과 차이" in description


def test_answer_prompt_does_not_call_future_days_missing() -> None:
    # 12/15 운영 확인: 이번 주 걸음 답 끝에 "나머지 날은 기록이 없어요" (16~20일은 아직 안 온 날)
    prompt = (Path(__file__).parents[1] / "prompts" / "chatbot_answer.txt").read_text(encoding="utf-8")

    assert "오늘 이후 날" in prompt


def test_answer_prompt_names_compared_week_from_facts() -> None:
    # 12/15 운영 확인: "지난주(12월 7일~13일) … 지난주(11월 30일~12월 6일)보다"처럼 두 주를 다 "지난주"라고 부름
    prompt = (Path(__file__).parents[1] / "prompts" / "chatbot_answer.txt").read_text(encoding="utf-8")

    assert "compare_name" in prompt


def test_answer_prompt_compare_name_ignores_question_wording_and_has_no_fixed_date() -> None:
    # 질문에 "지난주"가 있어도 이름은 compare_name으로, 예시 날짜를 하이쿠가 베끼면 비교 기간이 틀려짐 (#436 리뷰)
    prompt = (Path(__file__).parents[1] / "prompts" / "chatbot_answer.txt").read_text(encoding="utf-8")
    compare_line = next(line for line in prompt.splitlines() if "compare_name" in line)

    assert "질문에 쓴 말과 상관없이" in compare_line
    assert re.search(r"\d+\s*월", compare_line) is None


def test_tools_package_import_registers_record_review_tool() -> None:
    code = (
        "import ai_worker.chatbot.tools; from ai_worker.chatbot.tool_base import TOOLS; "
        "assert type(TOOLS['record_review']).__name__ == 'RecordReviewTool'"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_description_leaves_diagnosis_criteria_questions() -> None:
    # 12/15 성은 배포 점검: "고혈압 기준", "당뇨 기준"에 이번 주 기록 요약으로 답함
    assert "진단 기준을 물으면" in RecordReviewTool().description


def test_answer_prompt_keeps_alert_meaning() -> None:
    prompt = (Path(__file__).parents[1] / "prompts" / "chatbot_answer.txt").read_text(encoding="utf-8")

    assert "병을 가리는 기준은 아니에요" in prompt


def test_alert_meaning_passes_answer_check() -> None:
    # 뜻 문장을 LLM이 그대로 쓰면 금지어 검사("진단" 등)에 걸려 기본 문장으로 바뀌던 것 (#437 지연, CodeRabbit)
    assert forbidden_hits(ALERT_MEANING, ["record_review"], RecordReviewTool.forbidden_phrases) == []


def test_answer_prompt_reads_date_info() -> None:
    # LLM은 오늘을 모름 → facts의 date_info로 오늘과 아직 안 온 날을 알려 줌 (12/15 멘토링)
    prompt = (Path(__file__).parents[1] / "prompts" / "chatbot_answer.txt").read_text(encoding="utf-8")

    assert "date_info.today" in prompt
    assert "date_info.not_yet" in prompt
