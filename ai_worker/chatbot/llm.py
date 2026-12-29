"""챗봇 LLM 호출 (공통 틀 2, 3절). 의도 분류, 1회차 툴 콜링, 2회차 답 쓰기.

테스트는 ChatLLM 모양의 스텁을 넣음 (실제 API 안 부름).
네트워크, API 오류는 그대로 올려서 워커가 3번까지 재시도함. 형식 오류는 ChatFormatError → 도구 고르기면 llm_error, 답 쓰기면 Tool의 기본 문장.
"""

import asyncio
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ai_worker.chatbot.intent import Intent
from ai_worker.chatbot.tool_base import Tool

MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts"
TOOLS_PROMPT = PROMPT_DIR / "chatbot_tools.txt"
ANSWER_PROMPT = PROMPT_DIR / "chatbot_answer.txt"
INTENT_PROMPT = PROMPT_DIR / "chatbot_intent.txt"
ANSWER_REMINDER_PROMPT = PROMPT_DIR / "chatbot_answer_reminder.txt"
INTENTS: tuple[Intent, ...] = ("HEALTH_RECORD", "MEDICAL", "OUT_OF_SCOPE")
# 앞 대화의 답이 문장이라 생각 없는 하이쿠가 그 모양을 따라 JSON을 빼먹음 (12/17 운영 "그럼 지난주는?" format 오류).
# 시스템 프롬프트만으론 안 지켜져서 마지막 질문 끝에 한 번 더 붙임
ANSWER_FORMAT_REMINDER = (
    "\n\n" + ANSWER_REMINDER_PROMPT.read_text(encoding="utf-8").strip()
)  # 프롬프트는 prompts/에 (AGENTS.md 5절, #518 현영)
MAX_TOOLS = 2  # 공통 틀 6절
_SEMAPHORE = asyncio.Semaphore(3)  # 추천과 같은 방식으로 동시 호출 수 제한 (프로세스별)


class ChatFormatError(RuntimeError):
    """답 모양이 틀림 (빈 답, max_tokens로 잘림, JSON 아님). 다시 불러도 같을 수 있어 재시도하지 않음."""

    usage: "Usage | None" = None  # 호출은 했으니 사용량은 기록함
    reason: str = "format"  # 가드레일 로그 이름. max_tokens로 잘린 건 따로 보이게 "max_tokens" (12/17 현영)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any] = field(default_factory=dict)


class ChatLLM(Protocol):
    async def classify(self, question: str) -> tuple[Intent, Usage]: ...

    async def pick_tools(
        self, question: str, history: list[dict[str, str]], tools: list[Tool]
    ) -> tuple[list[ToolCall], Usage]: ...

    async def write_answer(
        self, question: str, history: list[dict[str, str]], facts: dict[str, Any]
    ) -> tuple[str, Usage]: ...


def history_messages(history: list[dict[str, str]]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for turn in history:
        messages += [{"role": "user", "content": turn["question"]}, {"role": "assistant", "content": turn["answer"]}]
    return messages


def tool_specs(tools: list[Tool]) -> list[dict[str, Any]]:
    return [
        {"name": tool.name, "description": tool.description, "input_schema": tool.args_model.model_json_schema()}
        for tool in tools
    ]


def parse_answer(text: str) -> str:
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        answer = json.loads(content)["answer"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ChatFormatError('답이 {"answer"} JSON이 아님') from exc
    if not isinstance(answer, str):
        raise ChatFormatError("answer가 문자열이 아님")
    return answer.strip()


def _usage_of(message: Any) -> Usage:
    usage = message.usage
    return Usage(
        input_tokens=usage.input_tokens or 0,
        output_tokens=usage.output_tokens or 0,
        cache_creation_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
        cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
    )


def _system(path: Path) -> list[dict[str, Any]]:
    # 고정 시스템 프롬프트는 Prompt Caching (CLAUDE.md 5절)
    return [{"type": "text", "text": path.read_text(encoding="utf-8"), "cache_control": {"type": "ephemeral"}}]


def preload_sdk() -> None:
    """워커가 켜질 때 SDK를 미리 불러옴. 첫 질문 때 불러오면 의도 분류 제한 2초를 넘겨 규칙으로 갈림 (12/23 반복 시험)."""
    import anthropic.resources.messages  # noqa: F401  client.messages가 처음 쓸 때 불러오는 모듈까지


class AnthropicChat:
    """SDK는 호출할 때 가져옴 (추천 AnthropicSelector와 같은 방식). 워커는 시작할 때 preload_sdk로 미리 불러 둠."""

    async def _create(self, **kwargs: Any) -> Any:
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY가 설정되지 않았어")
        from anthropic import AsyncAnthropic

        async with asyncio.timeout(60), _SEMAPHORE, AsyncAnthropic(timeout=40.0, max_retries=0) as client:
            return await client.messages.create(model=MODEL, **kwargs)

    async def classify(self, question: str) -> tuple[Intent, Usage]:
        # 생각 켬 + 1024 (12/15 실측 : 켬 93.3%, 끔은 한 단어 형식을 27번 어김)
        message = await self._create(
            max_tokens=1024,
            thinking={"type": "adaptive"},
            system=_system(INTENT_PROMPT),
            messages=[{"role": "user", "content": question}],
        )
        usage = _usage_of(message)
        text = "".join(block.text for block in message.content if block.type == "text").strip()
        for intent in INTENTS:
            if text == intent:
                return intent, usage
        error = ChatFormatError("의도 분류 답이 세 값 중 하나가 아님")
        error.usage = usage
        raise error

    async def pick_tools(
        self, question: str, history: list[dict[str, str]], tools: list[Tool]
    ) -> tuple[list[ToolCall], Usage]:
        message = await self._create(
            # "너 뭐 할 수 있어?"처럼 맞는 도구가 없는 질문은 생각이 길어 512면 절반쯤 잘려 llm_error (12/21 운영, 실측 최대 1032)
            max_tokens=2048,
            system=_system(TOOLS_PROMPT),
            tools=tool_specs(tools),
            messages=[*history_messages(history), {"role": "user", "content": question}],
        )
        calls = [ToolCall(block.name, dict(block.input)) for block in message.content if block.type == "tool_use"]
        if message.stop_reason == "max_tokens" and not calls:
            # 잘려서 고르지 못한 걸 "고를 Tool 없음"(범위 밖)으로 숨기지 않음
            error = ChatFormatError("도구 고르기가 max_tokens로 잘림")
            error.usage, error.reason = _usage_of(message), "max_tokens"
            raise error
        return calls[:MAX_TOOLS], _usage_of(message)

    async def write_answer(
        self, question: str, history: list[dict[str, str]], facts: dict[str, Any]
    ) -> tuple[str, Usage]:
        prompt = json.dumps({"question": question, "facts": facts}, ensure_ascii=False, default=str)
        message = await self._create(
            max_tokens=1024,  # 한국어는 토큰이 많아 300자 + JSON이 600을 넘기도 함 (12/12 실제 혈압 질문에서 잘림)
            # 하이쿠 5.5는 생각이 기본으로 켜져 답 글자 전에 800~1000토큰을 써서 1024에 잘림 (12/17 운영 혈압 질문 FAILED).
            # facts를 문장으로 옮기는 단계라 생각 없이 씀 (끄면 140토큰쯤)
            thinking={"type": "disabled"},
            system=_system(ANSWER_PROMPT),
            messages=[*history_messages(history), {"role": "user", "content": prompt + ANSWER_FORMAT_REMINDER}],
        )
        usage = _usage_of(message)
        try:
            if message.stop_reason == "max_tokens":
                error = ChatFormatError("max_tokens로 잘림")
                error.reason = "max_tokens"
                raise error
            text = "".join(block.text for block in message.content if block.type == "text")
            return parse_answer(text), usage
        except ChatFormatError as exc:
            exc.usage = usage
            raise
