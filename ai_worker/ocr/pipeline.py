"""결과지 한 장을 읽는 순서 (api.md 4-6-3 2~8번). 워커 연결은 ai_worker/tasks/ocr_runner.py."""

import re
import time
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from ai_worker.ocr.clova import OcrReader
from ai_worker.ocr.document import PdfLockedError, read_words
from ai_worker.ocr.fields import FIELDS, Values, in_range, to_value
from ai_worker.ocr.layout import group_lines
from ai_worker.ocr.llm_extract import ExtractError, Extractor
from ai_worker.ocr.masking import mask_lines
from ai_worker.ocr.regex_extract import extract

_NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass
class OcrResult:
    values: Values
    needs_check: list[str]
    usages: list[dict[str, int]] = field(default_factory=list)  # LLM 호출마다 (llm_usage_logs)
    is_llm_ok: bool = True
    timings_ms: dict[str, int] = field(default_factory=dict)
    reason: str | None = None  # 읽지 못한 까닭이 정해진 때만 (PDF_LOCKED, PDF_UNREADABLE)

    @property
    def found_count(self) -> int:
        return sum(value is not None for value in self.values.values())


def numbers_in(lines: list[str]) -> set[Decimal]:
    """마스킹된 원문에 있는 숫자 (숫자 대조용, 6번). 44와 44.0은 같은 값."""
    found = set()
    for number in _NUMBER.findall(" ".join(lines).replace(",", "")):
        try:
            found.add(Decimal(number).normalize())
        except InvalidOperation:
            continue
    return found


def grounded(field: str, value: Any, numbers: set[Decimal]) -> bool:
    """LLM 값이 원문에 있는 숫자인가. 날짜는 연, 월, 일 숫자가 모두 있어야 함."""
    if field == "checked_on":
        return all(Decimal(part).normalize() in numbers for part in (value.year, value.month, value.day))
    return Decimal(value).normalize() in numbers


def merge(regex_values: Values, llm_values: Values) -> tuple[Values, list[str]]:
    """같으면 그 값. 다르면 숫자 대조를 통과한 LLM 값을 먼저(없으면 정규식) + 확인 필요 (7번).

    12/12 벤치(가상 결과지 20장): LLM 98.7%, 정규식 83.3%. 참고치가 결과보다 앞에 있는 결과지에서 정규식이 참고치를 집음
    → 둘이 다를 땐 LLM 쪽. LLM이 못 찾은 칸만 정규식이 채움 (docs/bench/ocr)
    """
    merged: Values = {}
    needs_check: list[str] = []
    for name in FIELDS:
        regex_value, llm_value = regex_values.get(name), llm_values.get(name)
        merged[name] = llm_value if llm_value is not None else regex_value
        if regex_value != llm_value:
            needs_check.append(name)
    return merged, needs_check


async def read_checkup(image: bytes, today: date, reader: OcrReader, extractor: Extractor) -> OcrResult:
    started = time.perf_counter()
    timings: dict[str, int] = {}

    def lap(step: str) -> None:
        timings[step] = round((time.perf_counter() - started) * 1000)

    try:
        read = await read_words(image, reader)
    except PdfLockedError:
        return OcrResult(dict.fromkeys(FIELDS), [], reason="PDF_LOCKED")
    lines = mask_lines(group_lines(read.words))
    lap("ocr")
    if read.has_garbled_pages and not lines:  # 모든 쪽이 깨짐 → LLM 부를 필요 없음
        return OcrResult(dict.fromkeys(FIELDS), [], reason="PDF_UNREADABLE")
    regex_values = extract(lines)
    usages: list[dict[str, int]] = []
    is_llm_ok = True
    try:
        # 숫자 없는 줄(설명 문장)은 빼고 보냄. 20쪽짜리 종합검진도 입력이 짧아짐
        raw, usage = await extractor.extract([line for line in lines if any(ch.isdigit() for ch in line)])
        usages.append(usage)
        numbers = numbers_in(lines)
        llm_values: Values = {}
        for name in FIELDS:
            value = to_value(name, raw.get(name))
            llm_values[name] = value if value is not None and grounded(name, value, numbers) else None
    except ExtractError as exc:
        is_llm_ok = False
        usages.append(exc.usage or {})
        llm_values = dict.fromkeys(FIELDS)
    lap("llm")
    merged, needs_check = merge(regex_values, llm_values)
    values = in_range(merged, today)
    needs_check = [name for name in needs_check if values[name] is not None]  # 범위 검사로 비운 칸은 강조 안 함
    lap("total")
    result = OcrResult(values, needs_check, usages, is_llm_ok, timings)
    if read.has_garbled_pages and result.found_count == 0:  # 깨진 쪽에 수치가 있었을 것 → 캡처 부탁
        result.reason = "PDF_UNREADABLE"
    return result
