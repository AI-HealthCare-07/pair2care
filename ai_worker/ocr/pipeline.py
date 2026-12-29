"""결과지 한 장을 읽는 순서 (api.md 4-6-3 2~8번). 워커 연결은 ai_worker/tasks/ocr_runner.py."""

import re
import time
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from ai_worker.ocr.clova import OcrReader
from ai_worker.ocr.document import PdfLockedError, PdfWrongPasswordError, read_words
from ai_worker.ocr.fields import FIELDS, Values, in_range, to_value
from ai_worker.ocr.layout import group_lines
from ai_worker.ocr.llm_extract import ExtractError, Extractor
from ai_worker.ocr.masking import mask_lines
from ai_worker.ocr.regex_extract import extract_with_doubts

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_DATE = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
# 검사 이름, 표 제목에 들어가는 말 (값이 다른 줄에 있어도 LLM이 어느 칸인지 알게)
_TABLE_WORDS = re.compile(
    "혈압|수축기|이완기|혈당|허리|중성지방|콜레스테롤|HDL|TG|당화|A1c|검진일|결과|참고", re.IGNORECASE
)


@dataclass
class OcrResult:
    values: Values
    needs_check: list[str]
    usages: list[dict[str, int]] = field(default_factory=list)  # LLM 호출마다 (llm_usage_logs)
    is_llm_ok: bool = True
    timings_ms: dict[str, int] = field(default_factory=dict)
    reason: str | None = None  # 읽지 못한 까닭이 정해진 때만 (PDF_LOCKED, PDF_WRONG_PASSWORD, PDF_UNREADABLE)
    llm_error: str | None = None  # LLM 칸 옮기기가 실패한 까닭 (ExtractError.reason). 정규식 값만 남음, 로그용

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


def grounded(field: str, value: Any, numbers: set[Decimal], lines: list[str] | None = None) -> bool:
    """LLM 값이 원문에 있는 숫자인가. 날짜는 원문의 날짜 꼴(2026.11.20, 2026-11-20, 2026년 11월 20일)과 맞아야 함."""
    if field == "checked_on":
        return value in dates_in(lines or [])
    return Decimal(value).normalize() in numbers


def dates_in(lines: list[str]) -> set[date]:
    """원문 날짜. 점 날짜는 numbers_in에서 2026.11 같은 소수로 갈려서 따로 읽음 (#382 CodeRabbit)."""
    found = set()
    for year, month, day in _DATE.findall(" ".join(lines)):
        try:
            found.add(date(int(year), int(month), int(day)))
        except ValueError:
            continue
    return found


def llm_lines(lines: list[str]) -> list[str]:
    """LLM에 보낼 줄 : 숫자 있는 줄 + 검사 이름이나 표 제목 줄 (이름과 값이 다른 줄인 표, #382 CodeRabbit).
    설명 문장만 있는 줄은 뺌 (20쪽 종합검진도 입력이 짧아짐)."""
    return [line for line in lines if any(ch.isdigit() for ch in line) or _TABLE_WORDS.search(line)]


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


async def read_checkup(
    image: bytes, today: date, reader: OcrReader, extractor: Extractor, pdf_password: str | None = None
) -> OcrResult:
    started = time.perf_counter()
    timings: dict[str, int] = {}

    def lap(step: str) -> None:
        timings[step] = round((time.perf_counter() - started) * 1000)

    try:
        read = await read_words(image, reader, pdf_password)
    except PdfWrongPasswordError:
        return OcrResult(dict.fromkeys(FIELDS), [], reason="PDF_WRONG_PASSWORD")
    except PdfLockedError:
        return OcrResult(dict.fromkeys(FIELDS), [], reason="PDF_LOCKED")
    lines = mask_lines(group_lines(read.words))
    lap("ocr")
    if read.has_garbled_pages and not lines:  # 모든 쪽이 깨짐 → LLM 부를 필요 없음
        return OcrResult(dict.fromkeys(FIELDS), [], reason="PDF_UNREADABLE")
    regex_values, doubts = extract_with_doubts(lines)
    usages: list[dict[str, int]] = []
    llm_error: str | None = None
    try:
        # 숫자 없는 줄(설명 문장)은 빼고 보냄. 20쪽짜리 종합검진도 입력이 짧아짐
        raw, usage = await extractor.extract(llm_lines(lines))
        usages.append(usage)
        numbers = numbers_in(lines)
        llm_values: Values = {}
        for name in FIELDS:
            value = to_value(name, raw.get(name))
            llm_values[name] = value if value is not None and grounded(name, value, numbers, lines) else None
    except ExtractError as exc:
        llm_error = exc.reason
        usages.append(exc.usage or {})
        llm_values = dict.fromkeys(FIELDS)
    lap("llm")
    merged, needs_check = merge(regex_values, llm_values)
    # 한 줄에 범위 안 후보가 둘 이상이면 둘이 같은 값을 골라도 확인 필요 (같은 취소값을 고를 수 있음)
    needs_check = [name for name in FIELDS if name in needs_check or name in doubts]
    values = in_range(merged, today)
    needs_check = [name for name in needs_check if values[name] is not None]  # 범위 검사로 비운 칸은 강조 안 함
    lap("total")
    result = OcrResult(values, needs_check, usages, llm_error is None, timings, llm_error=llm_error)
    if read.has_garbled_pages and result.found_count == 0:  # 깨진 쪽에 수치가 있었을 것 → 캡처 부탁
        result.reason = "PDF_UNREADABLE"
    return result
