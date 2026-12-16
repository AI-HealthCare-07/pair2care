"""LLM 모킹 모드 (로컬 부하 테스트 전용, 12/15 멘토링 : LLM은 실제 호출 말고 0.3~0.5초 sleep으로).

지연 님 조건 (12/16) : 운영(ENV=prod)에선 env가 있어도 꺼짐, 켜지면 시작 로그 한 줄,
실패 말고 성공 모양 고정 응답(챗봇 2회차 답 쓰기·숫자 대조, 추천 저장까지 돌게), 모킹 중엔 사용량 로그를 안 쌓음.
"""

from datetime import date, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest

from ai_worker import llm_mock
from ai_worker.chatbot.answer_check import forbidden_hits
from ai_worker.chatbot.llm import Usage
from ai_worker.chatbot.pipeline import answer_question
from ai_worker.chatbot.tool_base import ToolContext
from app.models.health_logs import HealthLog, HealthLogType
from app.services.health_log_rules import KST


class FakeTool:
    def __init__(self, name: str) -> None:
        self.name = name


@pytest.fixture(autouse=True)
def no_sleep() -> AsyncMock:
    with patch("ai_worker.llm_mock.asyncio.sleep", new=AsyncMock()) as sleep:
        yield sleep


def test_mock_is_off_without_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MOCK_DELAY_MS", raising=False)

    assert llm_mock.mock_delay_seconds() is None


def test_mock_delay_comes_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MOCK_DELAY_MS", "400")
    monkeypatch.setenv("ENV", "local")

    assert llm_mock.mock_delay_seconds() == 0.4


def test_mock_is_off_in_prod_even_with_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MOCK_DELAY_MS", "400")
    monkeypatch.setenv("ENV", "prod")

    assert llm_mock.mock_delay_seconds() is None


@pytest.mark.parametrize("value", ["abc", "-1", "", "²", "٣"])  # 위첨자·아랍 숫자는 isdigit만으론 통과 (CodeRabbit)
def test_bad_value_means_off(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LLM_MOCK_DELAY_MS", value)
    monkeypatch.setenv("ENV", "local")

    assert llm_mock.mock_delay_seconds() is None


def test_clients_are_real_when_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MOCK_DELAY_MS", raising=False)

    # None이면 runner가 원래대로 AnthropicChat() 등을 만듦 (기존 테스트의 patch 자리 유지)
    assert llm_mock.mock_chat() is None
    assert llm_mock.mock_extractor() is None
    assert llm_mock.mock_selector() is None


def test_clients_are_mock_when_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MOCK_DELAY_MS", "400")
    monkeypatch.setenv("ENV", "local")

    assert isinstance(llm_mock.mock_chat(), llm_mock.MockChat)
    assert isinstance(llm_mock.mock_extractor(), llm_mock.MockExtractor)
    assert isinstance(llm_mock.mock_selector(), llm_mock.MockSelector)


async def test_mock_chat_answers_in_success_shape(no_sleep: AsyncMock) -> None:
    chat = llm_mock.MockChat(0.4)

    intent, _ = await chat.classify("지난주 혈압 어땠어?")
    calls, _ = await chat.pick_tools("지난주 혈압 어땠어?", [], [FakeTool("meal_record"), FakeTool("record_review")])
    answer, usage = await chat.write_answer("지난주 혈압 어땠어?", [], {"records": {}})

    assert intent == "HEALTH_RECORD"
    assert [call.name for call in calls] == ["record_review"]  # 실제 Tool 실행(DB 조회)까지 돌게
    assert usage == Usage()
    assert not any(ch.isdigit() for ch in answer)  # 숫자 대조(facts에 없는 숫자)에 안 걸림
    assert forbidden_hits(answer, ["record_review"], []) == []
    assert no_sleep.await_count == 3  # 호출마다 0.4초


async def test_mock_chat_picks_first_tool_when_no_record_review() -> None:
    calls, _ = await llm_mock.MockChat(0.4).pick_tools("오늘 나트륨?", [], [FakeTool("meal_record")])

    assert [call.name for call in calls] == ["meal_record"]


async def test_mock_selector_picks_allowed_id() -> None:
    selected, tokens = await llm_mock.MockSelector(0.4).choose("prompt", ["KDCA-01", "KDCA-02"])

    assert selected == "KDCA-01"
    assert tokens["input_tokens"] == 0


async def test_mock_extractor_returns_empty_values() -> None:
    values, tokens = await llm_mock.MockExtractor(0.4).extract(["혈압 128/82"])

    assert values == {}
    assert tokens["output_tokens"] == 0


def test_usage_logs_are_skipped_only_while_mocking(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "local")
    monkeypatch.setenv("LLM_MOCK_DELAY_MS", "400")
    assert llm_mock.skip_usage_logs() is True

    monkeypatch.delenv("LLM_MOCK_DELAY_MS")
    assert llm_mock.skip_usage_logs() is False


def test_startup_line_only_when_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MOCK_DELAY_MS", raising=False)
    assert llm_mock.startup_line() is None

    monkeypatch.setenv("ENV", "local")
    monkeypatch.setenv("LLM_MOCK_DELAY_MS", "400")
    assert llm_mock.startup_line() == "LLM 모킹 모드 켜짐 : 실제 호출 대신 0.4초 쉬고 고정 응답 (로컬 부하 테스트 전용)"


async def test_mock_chat_runs_the_whole_pipeline_in_success_shape() -> None:
    # 지연 님 조건 : 실패로 돌리면 2회차 답 쓰기와 숫자 대조가 빠져 실제보다 가볍게 재짐 → 성공 경로를 끝까지 타는지
    ctx = ToolContext(user_id=7, today=date(2026, 12, 9), now=datetime(2026, 12, 9, 13, 0, tzinfo=KST))
    this_week = [
        HealthLog(
            id=1,
            user_id=7,
            log_type=HealthLogType.STEPS,
            value=Decimal("6000"),
            measured_at=datetime(2026, 12, 7, 9, tzinfo=KST),
        )
    ]
    rows = AsyncMock(side_effect=[this_week, []])

    with patch("ai_worker.chatbot.tools.record_review.HealthLogRepository.list_in_range", rows):
        result = await answer_question(ctx, "이번 주 걸음 어땠어?", [], llm_mock.MockChat(0.4))

    assert result.hold_reason is None
    assert result.tools == ["record_review"]
    assert result.answer.startswith(llm_mock.MOCK_ANSWER)  # 기본 문장(fallback)이 아니라 2회차 답이 쓰임
    assert rows.await_count == 2  # 실제 Tool이 이번 주, 지난주를 읽음
