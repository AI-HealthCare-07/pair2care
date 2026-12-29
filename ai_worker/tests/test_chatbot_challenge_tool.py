"""챌린지 Tool (ai_worker/chatbot/tools/challenge_progress.py). DB 없이 저장소를 바꿔치기해서 확인함.

숫자 규칙은 app/tests/test_challenge_chat_rules.py, 실제 DB 조회는 app/tests/challenge_apis/test_challenge_chat_tool_db.py에서 봄.
여기서는 인자 검증, 저장소 호출(ctx 값만), no_data 갈림, ToolResult 모양, 등록만 봄.
"""

import subprocess
import sys
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from ai_worker.chatbot.tool_base import ToolContext, ToolResult
from ai_worker.chatbot.tools.challenge_progress import ChallengeProgressArgs, ChallengeProgressTool
from app.services.challenge_chat_rules import NOT_COUNTED_JOINED_AFTER
from app.services.health_log_rules import KST

MODULE = "ai_worker.chatbot.tools.challenge_progress"
CTX = ToolContext(user_id=7, today=date(2026, 12, 9), now=datetime(2026, 12, 9, 13, 0, tzinfo=KST))
OLD_JOIN = datetime(2026, 11, 20, 9, tzinfo=KST)


def joined(
    challenge_id: int, target: int, my_target: int | None = None, joined_at: datetime | None = OLD_JOIN
) -> tuple[SimpleNamespace, SimpleNamespace]:
    challenge = SimpleNamespace(id=challenge_id, times_per_week=target)
    membership = SimpleNamespace(times_per_week=my_target, joined_at=joined_at)
    return challenge, membership


class ChallengeProgressToolTests(IsolatedAsyncioTestCase):
    def repo(self, rows: list[Any], dates: dict[int, list[date]]) -> tuple[AsyncMock, AsyncMock]:
        list_joined = AsyncMock(return_value=rows)
        checked = AsyncMock(return_value=dates)
        for item in (
            patch(f"{MODULE}.ChallengeRepository.list_active_joined", list_joined),
            patch(f"{MODULE}.ChallengeRepository.checked_dates_by_challenge", checked),
        ):
            item.start()
            self.addCleanup(item.stop)
        return list_joined, checked

    async def test_this_week_reads_only_ctx_user_and_this_monday(self) -> None:
        list_joined, checked = self.repo(
            [joined(1, 2), joined(2, 4)],
            {1: [date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)], 2: [date(2026, 12, 7), date(2026, 12, 9)]},
        )

        result = await ChallengeProgressTool().run(CTX, ChallengeProgressArgs())

        list_joined.assert_awaited_once_with(CTX.user_id)
        checked.assert_awaited_once_with(CTX.user_id, [1, 2], date(2026, 12, 7))
        assert result == ToolResult(
            tool="challenge_progress",
            status="ok",
            facts={
                "period": "this_week",
                "checked_count": 5,
                "counted_checks": 4,
                "target_checks": 6,
                "achievement_percent": 67,
                "remaining_checks": 2,
                "result": "IN_PROGRESS",
                "has_multiple_challenges": True,
            },
        )

    async def test_my_own_target_wins_over_challenge_target(self) -> None:
        # 짝꿍 챌린지처럼 개인 목표가 있으면 그것 (times_per_week_of, 7-3과 같음)
        self.repo([joined(1, 5, my_target=2)], {1: [date(2026, 12, 7)]})

        result = await ChallengeProgressTool().run(CTX, ChallengeProgressArgs())

        assert result.facts["target_checks"] == 2

    async def test_last_week_reads_last_monday_for_joined_before_this_week_only(self) -> None:
        _, checked = self.repo(
            [joined(1, 3), joined(2, 3, joined_at=datetime(2026, 12, 8, 9, tzinfo=KST))],
            {1: [date(2026, 12, 1), date(2026, 12, 2)]},
        )

        result = await ChallengeProgressTool().run(CTX, ChallengeProgressArgs(period="last_week"))

        checked.assert_awaited_once_with(CTX.user_id, [1], date(2026, 11, 30))
        assert result.status == "ok"
        assert result.facts["target_basis"] == "CURRENT_TARGET"
        assert (result.facts["checked_count"], result.facts["target_checks"]) == (2, 3)
        assert result.facts["not_counted"] == [NOT_COUNTED_JOINED_AFTER]

    async def test_no_joined_challenge_is_no_challenge_without_reading_checks(self) -> None:
        _, checked = self.repo([], {})

        for period in ("this_week", "last_week"):
            result = await ChallengeProgressTool().run(CTX, ChallengeProgressArgs(period=period))
            assert result == ToolResult("challenge_progress", "no_data", {"period": period}, "NO_CHALLENGE")
        checked.assert_not_awaited()

    async def test_nothing_to_count_last_week_is_no_challenge_in_period(self) -> None:
        _, checked = self.repo(
            [joined(1, 3, joined_at=datetime(2026, 12, 8, tzinfo=KST)), joined(2, 2, joined_at=None)], {}
        )

        result = await ChallengeProgressTool().run(CTX, ChallengeProgressArgs(period="last_week"))

        assert result == ToolResult("challenge_progress", "no_data", {"period": "last_week"}, "NO_CHALLENGE_IN_PERIOD")
        checked.assert_not_awaited()

    async def test_this_week_counts_new_challenges(self) -> None:
        # 이번 주는 참여 시각과 상관없이 지금 참여 중인 챌린지 전부 (7-3과 같음)
        self.repo([joined(1, 3, joined_at=datetime(2026, 12, 9, 8, tzinfo=KST)), joined(2, 2, joined_at=None)], {})

        result = await ChallengeProgressTool().run(CTX, ChallengeProgressArgs())

        assert result.status == "ok" and result.facts["target_checks"] == 5

    async def test_fallback_text_uses_result_only(self) -> None:
        self.repo([joined(1, 3)], {1: [date(2026, 12, 7), date(2026, 12, 8)]})
        tool = ChallengeProgressTool()

        result = await tool.run(CTX, ChallengeProgressArgs())

        assert tool.fallback_text(result) == (
            "이번 주 챌린지를 2번 체크했어요. 목표 3번 중 2번을 채워 달성률은 67%이고, 목표까지 1번 남았어요."
        )
        assert tool.fallback_text(
            ToolResult("challenge_progress", "no_data", {"period": "last_week"}, "NO_CHALLENGE")
        ) == (
            "지금 참여 중인 챌린지가 없어서 지난주 기록을 여기서 셀 수 없어요. "
            "이미 끝냈거나 나간 챌린지의 기록은 여기서 세지 않아요."
        )


@pytest.mark.parametrize(
    "raw",
    [
        {"period": "next_week"},
        {"period": "LAST_WEEK"},
        {"period": None},
        {"user_id": 3},  # 다른 사람 기록을 인자로 고를 수 없음 (IN-4)
        {"challenge_id": 1},
        {"period": "this_week", "week_start": "2026-11-30"},
    ],
)
def test_args_reject_values_outside_allow_list(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ChallengeProgressArgs.model_validate(raw)


def test_args_default_is_this_week() -> None:
    assert ChallengeProgressArgs().period == "this_week"
    assert set(ChallengeProgressArgs.model_json_schema()["properties"]) == {"period"}


def test_tool_shape() -> None:
    tool = ChallengeProgressTool()

    assert tool.name == "challenge_progress"
    assert tool.args_model is ChallengeProgressArgs
    # 공통 1층, 2층 금지 표현은 공통 틀이 검사. "당시 목표"는 정상 안내에도 쓰여서 막지 않음
    assert tool.forbidden_phrases == ()
    # 지난주가 현재 목표 기준이라는 것과 합계만 있다는 것을 LLM이 Tool 설명에서 봐야 함
    for phrase in ("CURRENT_TARGET", "지금 목표 기준", "합계", "짝꿍", "record_review", "risk_explain"):
        assert phrase in tool.description


def test_tools_package_import_registers_challenge_tool() -> None:
    # 새 프로세스에서 tools 패키지만 불러와도 등록되는지 (공통 틀이 쓰는 경로)
    code = (
        "import ai_worker.chatbot.tools; from ai_worker.chatbot.tool_base import TOOLS; "
        "assert type(TOOLS['challenge_progress']).__name__ == 'ChallengeProgressTool'"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
