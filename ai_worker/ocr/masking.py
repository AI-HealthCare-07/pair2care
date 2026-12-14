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
# 구분자 없이 붙은 주민번호(13자리), 휴대폰(010 + 8자리). 검진 수치는 이렇게 길지 않음 (#382 CodeRabbit)
_RRN_PLAIN = re.compile(r"(?<!\d)\d{6}\s*[1-8]\d{6}(?!\d)")  # 띄어 쓴 "900101 1234567"도 (#392 CodeRabbit)
_PHONE_PLAIN = re.compile(r"(?<!\d)01[016789]\d{7,8}(?!\d)")
# 띄어 쓴 휴대폰 "010 1234 5678" (#391 CodeRabbit). 010~019로 시작하는 3-4-4 묶음만이라 "120 80" 같은 검사값은 안 걸림. "1,010 150"처럼 숫자 서식 안에서는 시작 안 함 (숫자 + 쉼표, 마침표 뒤만 막음. "비고,010 1234 5678"은 가림)
_PHONE_SPACED = re.compile(
    r"(?<!\d)010\s+\d{4}\s+\d{4}(?!\d)"  # 010은 늘 4-4라 "1.010 1234 5678"처럼 번호 매기기 뒤에 와도 가림 (#401 CodeRabbit)
    r"|(?<!\d)(?<!\d[,.])01[016789]\s+\d{3,4}\s+\d{4}(?!\d)"  # 옛 번호(3-4-4)는 "1,010 150 2024" 같은 수치와 헷갈려 숫자 서식 뒤는 뺌
)
_EMAIL = re.compile(r"\S+@\S+")
# 라벨 없는 머리말 "홍길동 님의 건강검진 결과", "검진결과홍길동님", "홍 길 동 귀하" : 님, 귀하가 붙은 줄은 통째로 뺌 (#382 현지 리뷰).
# 이름 경계를 글자로 가르면 띄워 읽거나 앞말과 붙은 이름에서 구멍이 나서 줄 단위로 (#382 CodeRabbit). 머리말이라 수치는 없음
_HONORIFIC = re.compile(r"[가-힣]\s*(?:님|귀\s*하)")  # OCR이 띄워 읽은 "귀 하"도
# 결과지 머리말은 "성명 … 생년월일 … 검진일 2025년 08월 02일"이 한 줄이라, 그 줄을 빼도 검진일 조각만은 남김 (생년월일은 안 남김)
_CHECKED_ON = re.compile(
    r"(?:검\s*진\s*일\s*자?|수\s*검\s*일|검\s*사\s*일)\s*[:：]?\s*20\d{2}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2}\s*일?"
)
MASK: Final = "[가림]"


def mask_lines(lines: list[str]) -> list[str]:
    masked = []
    for line in lines:
        compact = "".join(line.split())
        if any(label in compact for label in PERSONAL_LABELS) or _HONORIFIC.search(line):
            if checked_on := _CHECKED_ON.search(line):
                masked.append(checked_on.group())
            continue
        for pattern in (_RRN, _PHONE, _RRN_PLAIN, _PHONE_PLAIN, _PHONE_SPACED, _EMAIL):
            line = pattern.sub(MASK, line)
        masked.append(line)
    return masked
