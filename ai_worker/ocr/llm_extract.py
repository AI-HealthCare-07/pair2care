"""LLM 형식 맞춤 (4-6-3 5번, 멘토링 11/17). 마스킹된 줄만 보냄. 테스트는 스텁."""

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any, Protocol

from ai_worker.ocr.fields import FIELDS

MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")
PROMPT = Path(__file__).resolve().parent.parent / "prompts" / "checkup_ocr.txt"
_SEMAPHORE = asyncio.Semaphore(3)


class ExtractError(RuntimeError):
    """LLM 답이 JSON 칸 모양이 아님. 정규식 값만으로 결과를 냄."""

    usage: dict[str, int] | None = None
    reason: str = "format"  # 로그용 까닭 : format(JSON 아님), max_tokens(잘림), request(요청 실패), no_key


def extract_error(message: str, reason: str) -> ExtractError:
    error = ExtractError(message)
    error.reason = reason
    return error


class Extractor(Protocol):
    async def extract(self, lines: list[str]) -> tuple[dict[str, Any], dict[str, int]]: ...


def parse(text: str) -> dict[str, Any]:
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        body = json.loads(content)
    except ValueError as exc:
        raise ExtractError("JSON이 아님") from exc
    if not isinstance(body, dict):
        raise ExtractError("객체가 아님")
    return {field: body.get(field) for field in FIELDS}  # 모르는 키는 버림


class AnthropicExtractor:
    async def extract(self, lines: list[str]) -> tuple[dict[str, Any], dict[str, int]]:
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise extract_error(
                "ANTHROPIC_API_KEY가 설정되지 않았어", "no_key"
            )  # 재시도 말고 정규식 값만 남김 (#392 CodeRabbit)
        from anthropic import AsyncAnthropic

        try:
            async with asyncio.timeout(60), _SEMAPHORE, AsyncAnthropic(timeout=40.0, max_retries=0) as client:
                message = await client.messages.create(
                    model=MODEL,
                    max_tokens=512,
                    # 하이쿠 5.5는 생각이 기본으로 켜져 칸 JSON(70토큰쯤)을 쓰기 전에 한도를 다 씀 (12/17 챗봇 답 쓰기와 같은 원인, #493).
                    # 줄에 있는 숫자를 칸으로 옮기는 일이라 생각 없이 씀
                    thinking={"type": "disabled"},
                    system=[
                        {
                            "type": "text",
                            "text": PROMPT.read_text(encoding="utf-8"),
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                    messages=[{"role": "user", "content": "\n".join(lines)}],
                )
        except (
            Exception
        ) as exc:  # 시간 초과, SDK 오류도 정규식 값으로 결과를 냄 (4-6-3, #382 CodeRabbit). 취소는 그대로
            raise extract_error(f"요청 실패 {type(exc).__name__}", "request") from exc
        usage = message.usage
        tokens = {
            "input_tokens": usage.input_tokens or 0,
            "output_tokens": usage.output_tokens or 0,
            "cache_creation_tokens": getattr(usage, "cache_creation_input_tokens", 0) or 0,
            "cache_read_tokens": getattr(usage, "cache_read_input_tokens", 0) or 0,
        }
        try:
            if message.stop_reason == "max_tokens":
                raise extract_error("max_tokens로 잘림", "max_tokens")
            return parse("".join(block.text for block in message.content if block.type == "text")), tokens
        except ExtractError as exc:
            exc.usage = tokens
            raise
