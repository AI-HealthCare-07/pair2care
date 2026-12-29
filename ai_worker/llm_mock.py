"""LLM 모킹 모드 : 로컬 부하 테스트에서 Claude 호출 대신 잠깐 쉬고 성공 모양의 고정 응답을 돌려줌.

12/15 멘토링 : "LLM은 외부 API라 실제 호출 말고 0.3~0.5초 sleep으로 모킹". 켜는 법 : LLM_MOCK_DELAY_MS=400
지연 님 조건 (12/16)
- 운영(ENV=prod)에서는 env가 있어도 꺼짐
- 켜지면 워커 시작 로그에 한 줄 (startup_line)
- 실패가 아니라 성공 모양 : 챗봇은 2회차 답 쓰기와 숫자 대조, 추천은 저장 단계까지 실제처럼 돌게
- 모킹 중엔 llm_usage_logs를 안 쌓음 (skip_usage_logs) → 비용 집계가 안 섞임
"""

import asyncio
import os
from typing import TYPE_CHECKING, Any, Final

from ai_worker.chatbot.llm import ToolCall, Usage

if TYPE_CHECKING:
    from ai_worker.chatbot.intent import Intent
    from ai_worker.chatbot.tool_base import Tool

ENV_KEY: Final = "LLM_MOCK_DELAY_MS"
PREFERRED_TOOL: Final = "record_review"  # 고를 수 있으면 DB를 읽는 기록 Tool (실제 Tool 실행까지 재려고)
# 숫자 없음 → 숫자 대조(facts에 없는 숫자)에 안 걸림, 금지어도 없음
MOCK_ANSWER: Final = "기록을 확인했어요. 자세한 값은 기록 탭에서 볼 수 있어요."
ZERO_TOKENS: Final = {"input_tokens": 0, "output_tokens": 0, "cache_creation_tokens": 0, "cache_read_tokens": 0}


def mock_delay_seconds() -> float | None:
    """켜져 있으면 쉬는 시간(초), 아니면 None. 운영이거나 값이 이상하면 꺼짐."""
    if os.getenv("ENV", "").lower() == "prod":
        return None
    raw = os.getenv(ENV_KEY, "").strip()
    if not (raw.isascii() and raw.isdigit()):  # "²", "٣"도 isdigit은 통과해서 ASCII 숫자만 (CodeRabbit)
        return None
    return int(raw) / 1000


def skip_usage_logs() -> bool:
    return mock_delay_seconds() is not None


def startup_line() -> str | None:
    delay = mock_delay_seconds()
    if delay is None:
        return None
    return f"LLM 모킹 모드 켜짐 : 실제 호출 대신 {delay}초 쉬고 고정 응답 (로컬 부하 테스트 전용)"


class MockChat:
    """AnthropicChat과 같은 모양. 의도 → 도구 고르기 → 답 쓰기 세 번 모두 쉬었다가 성공 모양으로."""

    def __init__(self, delay: float) -> None:
        self.delay = delay

    async def classify(self, question: str) -> tuple["Intent", Usage]:
        await asyncio.sleep(self.delay)
        return "HEALTH_RECORD", Usage()

    async def pick_tools(
        self, question: str, history: list[dict[str, str]], tools: list["Tool"]
    ) -> tuple[list[ToolCall], Usage]:
        await asyncio.sleep(self.delay)
        names = [tool.name for tool in tools]
        name = PREFERRED_TOOL if PREFERRED_TOOL in names else names[0]
        return [ToolCall(name, {})], Usage()

    async def write_answer(
        self, question: str, history: list[dict[str, str]], facts: dict[str, Any]
    ) -> tuple[str, Usage]:
        await asyncio.sleep(self.delay)
        return MOCK_ANSWER, Usage()


class MockExtractor:
    """결과지 수치 정리 : 빈 결과 → 정규식으로 읽은 값만 남음 (실패 경로가 아님)."""

    def __init__(self, delay: float) -> None:
        self.delay = delay

    async def extract(self, lines: list[str]) -> tuple[dict[str, Any], dict[str, int]]:
        await asyncio.sleep(self.delay)
        return {}, dict(ZERO_TOKENS)


class MockSelector:
    """오늘의 한 가지 : 허용 후보 첫 번째를 고름 → 저장 단계까지 돎."""

    def __init__(self, delay: float) -> None:
        self.delay = delay

    async def choose(self, prompt: str, allowed_ids: list[str]) -> tuple[str, dict[str, int]]:
        await asyncio.sleep(self.delay)
        return allowed_ids[0], dict(ZERO_TOKENS)


# 꺼져 있으면 None → 부르는 쪽이 원래대로 AnthropicChat() 등을 만듦.
# runner 안의 원래 이름(chatbot_runner.AnthropicChat 등)을 그대로 둬서 기존 테스트의 patch 자리가 안 바뀜


def mock_chat() -> MockChat | None:
    delay = mock_delay_seconds()
    return None if delay is None else MockChat(delay)


def mock_extractor() -> MockExtractor | None:
    delay = mock_delay_seconds()
    return None if delay is None else MockExtractor(delay)


def mock_selector() -> MockSelector | None:
    delay = mock_delay_seconds()
    return None if delay is None else MockSelector(delay)
