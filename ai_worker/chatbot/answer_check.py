"""LLM 답 확인 (OUT-1, OUT-2, OUT-4, 공통 틀 3, 4절).

OUT-3(판정 방향 일치)는 1차에서 하지 않음 (공통 틀 9절, 자동 채점에서 봄).
"""

import re
from collections.abc import Iterable, Iterator
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Final

from app.services.prediction.display_text import INDEX_NAME

ANSWER_MAX_CHARS: Final = 300

# 1층 : 모든 Tool 공통 (진단, 처방, 원인 단정). 2층 : 위험도 Tool이 아닌 답에만 (#318 7절)
COMMON_FORBIDDEN: Final = ("진단", "처방", "치료", "복용", "약을", "발병", "때문에")
# INDEX_NAME은 12/14 "위험도" 대신 쓰는 화면 이름(관리 지수). 사용자가 "위험도"라고도 물어서 둘 다 둠
RISK_ONLY_PHRASES: Final = ("위험도", INDEX_NAME, "위험 단계", "건강 나이")
INTERNAL_WORD: Final = "내부 말"
# facts, meal_record 같은 내부 영어 이름. 프롬프트로 막아도 "facts에 없어서"가 샌 걸 12/15 E2E에서 봄 (현지).
# 한글이 바로 붙어도("facts에") 잡히게 \b 대신 영문자 기준으로 끊음. mmHg, kcal 같은 단위는 밑줄이 없어 안 걸림
_INTERNAL_RE: Final = re.compile(
    r"(?<![A-Za-z])facts?(?![A-Za-z])|(?<![A-Za-z0-9_])[a-z]+(?:_[a-z]+)+(?![A-Za-z0-9_])", re.I
)
RISK_TOOL: Final = "risk_explain"
# 한국어 답에 잘못 섞인 외국어 (12/22 운영 "또는 이completed 이완기 90 이상")
FOREIGN_WORD: Final = "외국어"
# 글자 종류마다 따로 끊음 : 질문 "高血圧が心配"의 高血圧을 답에 써도 막지 않게 (#593 CodeRabbit)
_FOREIGN_RE: Final = re.compile(
    r"[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u1e00-\u1eff]{2,}"  # 악센트 붙은 영문 포함 (×, ÷는 뺌)
    r"|[\u0370-\u03ff]+"  # 그리스어
    r"|[\u0400-\u04ff]+"  # 키릴
    r"|[\u0590-\u0e7f]+"  # 히브리어, 아랍어, 힌디어 등 인도 문자, 태국어
    r"|[\u3041-\u30ff]+"  # 일본어 가나
    r"|[\u4e00-\u9fff]+"  # 한자
    r"|[\uff21-\uff3a\uff41-\uff5a]+"  # 전각 영문
)
# facts나 질문에 없어도 써도 되는 단위와 이름 (소문자로 비교. "hba"는 HbA1c, "mm", "hg"는 띄어 쓴 mm Hg)
_KNOWN_FOREIGN: Final = frozenset(
    ("mmhg", "mm", "hg", "mg", "dl", "kg", "cm", "ml", "km", "kcal", "bmi", "hba", "ldl", "hdl", "ai", "pair", "care")
)

# 저혈당 기록 답에서 주스를 권하며 "삼킬 수 있으면"을 뺌 (#704 CodeRabbit).
# 바꿔 쓴 말도 봄 (#704 지연 리뷰). "음료"만으로는 안 봄 : "음료를 주지 말고"는 권하는 말이 아님
NO_SWALLOW_CONDITION: Final = "삼킴 조건 없음"
_SWEET_DRINK: Final = re.compile(r"주스|쥬스|(?<![가-힣])단\s*음료|설탕물|사탕")
_CAN_SWALLOW: Final = re.compile(r"삼(?:킬|키실)\s*수\s*있(?:으면|으시면|다면|을\s*때)")
# 숫자 119만 보면 "119에 연락할 필요는 없어요"가 통과해서, 연락하라고 끝맺은 말만 받음 (#706 CodeRabbit)
_CALL_119: Final = re.compile(
    r"119(?:에|로|를)?\s*(?:(?:바로|즉시|꼭)\s*)?"
    r"(?:(?:연락|전화|신고)(?:하세요|하셔야\s*해요|해\s*주세요|해야\s*(?:해요|합니다|돼요)|하(?:시)?는\s*게\s*좋아요)"
    r"|불러\s*주세요|부르세요)(?=\s*(?:[.!]|$))"
)

# 숫자 + (천, 만) + 뒤에 붙은 글자. 소수, 쉼표 허용
_NUMBER = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(천|만)?\s*([가-힣%a-zA-Z]*)")
# 숫자 바로 뒤에서 부정한 것만 : "5000mg이 아니라", "5000mg은 기록과 달라요".
# "5000mg으로 다른 음식보다 많아요"처럼 숫자를 사실로 쓴 말은 막혀야 해서 좁게 둠 (#662 성은 님, 현지 님 리뷰)
# 범위("5천mg이하가 아니에요")와 다시 뒤집은 말("다르지 않아요", "다르다고 할 수 없어요")도 부정이 아님.
# 뒤집는 말을 하나씩 막으면 빠지는 것이 생겨서, 부정이 거기서 끝난 말끝만 받음 (#662, #672 CodeRabbit)
_DENIED_NUMBER: Final = re.compile(
    r"(?<![\d.,])\d[\d,]*(?:\.\d+)?(?!\s?[a-zA-Z%가-힣]{0,6}\s?(?:이상|이하|미만|초과))\s?[a-zA-Z%가-힣]{0,6}?"
    r"(?:[이가은는] 아니(?:라|에요|예요|고|며)"
    r"|[은는] (?:(?:저장된 |실제 |하루 )?(?:기록|기준|기준치|값)[과와] (?:달라요|달라서|다르(?:고|며|니|지만|네요))"
    r"|맞지 않(?:아요|아서|고|으며|으니|지만|네요)))"
    r"(?![가-힣]| (?:할|말할|볼) 수)"
)
# 안 보는 숫자 : 날짜, 시각, 셈 단위 (4절 3번). 번, 회는 봄.
# 살, 세는 봄 : 건강 나이는 10살 단위로만 보여 줘서 "52세" 같은 지어낸 나이를 막아야 함 (#380 성은 리뷰)
_SKIP_UNITS: Final = ("년", "월", "일", "시", "분", "끼", "주", "가지", "종", "개월", "째")
_MULTIPLIER: Final = {"천": Decimal(1000), "만": Decimal(10000)}


def _numbers_with_unit(text: str, *, skip_units: bool) -> Iterator[tuple[Decimal, str]]:
    for whole, fraction, multiplier, unit in _NUMBER.findall(text):
        if skip_units and unit.startswith(_SKIP_UNITS):
            continue
        try:
            value = Decimal(whole.replace(",", "") + fraction)
        except InvalidOperation:
            continue
        yield (value * _MULTIPLIER[multiplier] if multiplier else value), unit


def _numbers_in(text: str, *, skip_units: bool) -> Iterator[Decimal]:
    return (value for value, _ in _numbers_with_unit(text, skip_units=skip_units))


def _walk(value: Any) -> Iterator[Any]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _walk(item)
    else:
        yield value


def allowed_numbers(facts_list: Iterable[dict[str, Any]]) -> set[Decimal]:
    """이번 턴 Tool facts의 모든 숫자 (문자열 속 숫자 포함). 소수면 반올림 정수도 허용 (4절 6번)."""
    allowed: set[Decimal] = set()
    for facts in facts_list:
        for value in _walk(facts):
            if isinstance(value, bool) or value is None:
                continue
            if isinstance(value, int | float | Decimal):
                allowed.add(Decimal(str(value)))
            elif isinstance(value, str):
                allowed.update(_numbers_in(value, skip_units=False))
    # 파이썬 round는 짝수 쪽이라 서버 round_one_decimal과 어긋남 → ROUND_HALF_UP
    allowed |= {value.quantize(Decimal("1"), ROUND_HALF_UP) for value in allowed}
    return {value.normalize() for value in allowed}


def unknown_numbers(answer: str, allowed: set[Decimal]) -> list[Decimal]:
    """답에 있는데 facts에 없는 숫자 (OUT-2). 값만 비교함."""
    # shortcut: 단위(mg과 g)를 구분하지 않고 값만 비교함. 단위가 달라 통과하는 오답이 자동 채점에서 보이면 단위까지 묶기
    return [value for value in _numbers_in(answer, skip_units=True) if value.normalize() not in allowed]


def without_denied_numbers(answer: str, question: str) -> str:
    """질문에 나온 숫자를 바로 부정한 부분을 뺀 답. 틀린 말을 바로잡은 답이 숫자 대조에 막히지 않게 (12/25 멘토링).

    부정하지 않은 숫자는 질문에 있어도 그대로 대조함 : "하루 기준치는 5000mg이에요"가 통과하면 안 됨.
    """
    asked = set(_numbers_in(question, skip_units=False))
    return _DENIED_NUMBER.sub(
        lambda match: "" if set(_numbers_in(match.group(), skip_units=False)) <= asked else match.group(), answer
    )


def unknown_number_units(answer: str, allowed: set[Decimal]) -> list[str]:
    """OUT-2 로그용 : facts에 없는 숫자의 단위만 (값은 건강 수치일 수 있어 안 남김). 단위가 없으면 "-"."""
    return [
        _unit_only(unit)
        for value, unit in _numbers_with_unit(answer, skip_units=True)
        if value.normalize() not in allowed
    ]


# OUT-2 로그에 남겨도 되는 단위만 (긴 것 먼저). 목록 밖 글자는 답의 일부라 "-"로 (#413 성은, CodeRabbit : "2 HIV예요"의 HIV가 로그에 남지 않게)
_LOG_UNITS: Final = (
    "인분", "개비", "시간", "단계", "걸음", "칼로리", "퍼센트",
    "점", "살", "세", "잔", "보", "번", "회", "개", "명", "캔", "병", "칸", "배",
    "kcal", "mmHg", "mg", "kg", "cm", "ml", "mL", "g", "L", "%",
)  # fmt: skip


def _unit_only(unit: str) -> str:
    """조사까지 붙어 잡힌 단위에서 목록에 있는 단위만 : "mg이에요" → "mg", "점에서" → "점", 목록에 없으면 "-"."""
    return next((known for known in _LOG_UNITS if unit.startswith(known)), "-")


def forbidden_hits(answer: str, tool_names: Iterable[str], tool_phrases: Iterable[str]) -> list[str]:
    """OUT-4 : 공통 금지 + Tool별 금지 + (위험도 Tool을 안 불렀으면) 위험도 말 + 내부 영어 이름."""
    names = set(tool_names)
    phrases = [*COMMON_FORBIDDEN, *tool_phrases]
    if RISK_TOOL not in names:
        phrases += RISK_ONLY_PHRASES
    hits = {phrase for phrase in phrases if phrase and phrase in answer}
    if _INTERNAL_RE.search(answer):
        hits.add(INTERNAL_WORD)  # 걸린 단어 대신 "내부 말"만 기록
    return sorted(hits)


def has_unknown_foreign(answer: str, facts_list: Iterable[dict[str, Any]], question: str) -> bool:
    """단위도 아니고 facts(음식, 짝꿍 이름 등)나 질문에도 없는 외국어가 답에 있는지."""
    sources = [question, *(value for facts in facts_list for value in _walk(facts) if isinstance(value, str))]
    known = _KNOWN_FOREIGN | {word.lower() for source in sources for word in _FOREIGN_RE.findall(source)}
    return any(word.lower() not in known for word in _FOREIGN_RE.findall(answer))


def lacks_swallow_condition(answer: str, facts_list: Iterable[dict[str, Any]]) -> bool:
    """저혈당 안내(glucose_guide low)가 있는 답이 주스, 단 음료 등을 말하며 "삼킬 수 있으면"이나 119 연락 안내를 뺐는지 (OUT-4)."""
    has_low_guide = any("low" in facts.get("glucose_guide", {}) for facts in facts_list)
    if not has_low_guide or _SWEET_DRINK.search(answer) is None:
        return False
    return _CAN_SWALLOW.search(answer) is None or _CALL_119.search(answer) is None


def is_bad_shape(answer: str | None) -> bool:
    """OUT-1 : 비었거나 300자를 넘음."""
    return not answer or not answer.strip() or len(answer) > ANSWER_MAX_CHARS
