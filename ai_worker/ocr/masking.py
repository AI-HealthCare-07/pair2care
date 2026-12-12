"""LLM에 보내기 전에 개인정보를 지움 (REQ-NFR-010). 검사 수치 줄만 남기는 게 목적."""

import re
from typing import Final

# 이 말이 있는 줄은 통째로 뺌 (값이 이름, 번호, 주소라서)
PERSONAL_LABELS: Final = (
    "성명",
    "이름",
    "주민",
    "생년월일",
    "연락처",
    "전화",
    "휴대",
    "핸드폰",
    "주소",
    "수검자",
    "등록번호",
    "사업장",
    "이메일",
)
_RRN = re.compile(r"\d{6}\s*-\s*[1-8*][\d*]{0,6}")  # 주민등록번호 (뒷자리 가림 포함)
_PHONE = re.compile(r"0\d{1,2}\s*[-.)]\s*\d{3,4}\s*[-.]\s*\d{4}")
_EMAIL = re.compile(r"\S+@\S+")
MASK: Final = "[가림]"


def mask_lines(lines: list[str]) -> list[str]:
    masked = []
    for line in lines:
        compact = "".join(line.split())
        if any(label in compact for label in PERSONAL_LABELS):
            continue
        for pattern in (_RRN, _PHONE, _EMAIL):
            line = pattern.sub(MASK, line)
        masked.append(line)
    return masked
