"""정규식 후보 (4-6-3 4번). 줄을 항목 이름마다 잘라 조각별로 읽음 (좌우 두 표면 한 줄에 항목이 둘).

참고치는 값으로 안 씀 : 앞에 비교 기호(`<100`, `>=60`)가 있거나, 뒤에 `미만`, `이상`, `이하`, `초과`, `~`가 붙은 숫자.
"""

import re
from collections import Counter
from datetime import date
from typing import Final

from ai_worker.ocr.fields import FIELDS, Values, in_range, to_value

# 칸 → 항목 이름 (공백 없이 적음, 찾을 땐 글자 사이 공백 허용)
LABELS: Final[dict[str, tuple[str, ...]]] = {
    "systolic_bp": ("수축기혈압", "수축기", "최고혈압"),  # 혈압이 두 줄로 나뉜 결과지
    "diastolic_bp": ("이완기혈압", "이완기", "최저혈압"),
    "fasting_glucose": ("공복혈당", "식전혈당", "혈당"),
    "waist_cm": ("허리둘레", "허리"),
    "triglyceride": ("트리글리세라이드", "중성지방", "TG"),
    "hdl_cholesterol": ("HDL콜레스테롤", "고밀도콜레스테롤", "HDL"),
    "hba1c": ("당화혈색소", "HbA1c", "A1c"),
}
BP_LABELS: Final = ("혈압",)
DATE_LABELS: Final = ("검진일자", "검진일", "수검일", "검사일", "검진날짜")
# 값을 안 읽는 다른 검사 이름. 조각을 끊는 데만 씀 ("LDL" 조각의 숫자가 HDL로 가지 않게)
OTHER_LABELS: Final = (
    "식후혈당",
    "LDL콜레스테롤",
    "저밀도콜레스테롤",
    "LDL",
    "총콜레스테롤",
    "혈색소",
    "신장",
    "체중",
    "체질량지수",
    "BMI",
)

# 숫자 중간에서 끊긴 조각("108"의 "10", "5.7"의 "5")도 막음.
# 공백 뒤 숫자는 막지 않음 : 종합검진 표는 "공복혈당 87 93 70~99"처럼 현재결과 뒤에 이전결과가 바로 옴
_REFERENCE_AFTER = r"(?!\s*(?:미만|이상|이하|초과|~)|\d|\.\d)"
_NUMBER = re.compile(r"(?<![<>≤≥=~\d.,])(\d+(?:\.\d+)?)" + _REFERENCE_AFTER)
_BP = re.compile(r"(?<![<>≤≥=~\d.])(\d{2,3})\s*/\s*(\d{2,3})" + _REFERENCE_AFTER)
# 이름 없이 "138 / 84 mmHg"만 있는 줄. 공단 결과지는 항목 이름과 값이 다른 줄로 나뉨 (12/26 실제 PDF)
_BP_WITH_UNIT = re.compile(r"(?<![<>≤≥=~\d./])(\d{2,3})\s*/\s*(\d{2,3})\s*mm\s*Hg" + _REFERENCE_AFTER, re.IGNORECASE)
# 공백 있는 비교식("< 100")과 범위 양쪽("70-99", "60 ~ 90")은 값을 찾기 전에 지움 (#382 CodeRabbit)
_REFERENCE = re.compile(r"[<>≤≥]=?\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*[~～\-–]\s*\d+(?:\.\d+)?")
# 이 말 뒤의 혈압은 안내 문구("정상 120/80 mmHg"). 값 뒤에 오는 판정("118 / 76 mmHg ■ 정상")이 있어 줄 전체를 빼지 않음 (#669 현지 리뷰)
# OCR이 띄워 읽은 "정 상"도 봄. "측정 상태", "측 정 상태"는 아님 (#669 CodeRabbit)
_GUIDE_AFTER = re.compile(r"(?:정상(?!\s*태)|목표|기준|(?<![가-힣])(?:정\s+상(?!\s*태)|목\s+표|기\s+준)).*")
# 안내어만 있는 줄. 숫자가 다음 줄로 나뉜 것 (#669 CodeRabbit). "■ 정상"은 판정이라 뺌
_GUIDE_ONLY = re.compile(
    r"\s*(?:판\s*정\s*)?(?:정\s*상|목\s*표|기\s*준)\s*(?:혈\s*압|범\s*위|수\s*치|치|값)?\s*[:：]?\s*"
)
# "식후 2시간 혈당", "식후 30분 혈당"처럼 사이에 시간이 낀 것도 "식후혈당"으로 봄 → 공복혈당에 안 감 (#392 CodeRabbit)
_AFTER_MEAL = re.compile(r"식\s*후\s*(?:\d+\s*(?:시간|분)\s*)?혈\s*당")
_DATE = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
_PREVIOUS_COLUMN = re.compile(r"(?:이전|지난|과거)(?:검사|검진)?(?:결과|수치)")
# "수정", "변경"은 소견란("생활습관 수정 권고")에도 나와서 뒤에 "발급"이 붙을 때만 봄
_CORRECTED = re.compile(r"정정|취소|(?:정\s*정|수\s*정|변\s*경)\s*발\s*급")

_KIND_OF: Final[dict[str, str]] = {
    **{label.lower(): field for field, labels in LABELS.items() for label in labels},
    **{label.lower(): "bp" for label in BP_LABELS},
    **{label.lower(): "date" for label in DATE_LABELS},
    **{label.lower(): "other" for label in OTHER_LABELS},
}
_ALL_LABELS = sorted(_KIND_OF, key=len, reverse=True)  # 긴 이름 먼저 ("공복혈당"이 "혈당"보다)
# 이름 글자 사이 공백은 허용 ("HDL 콜레스테롤"). 줄의 공백은 지우지 않음 : 지우면 ">=60 45"가 "6045"로 붙음
_LABEL_PATTERNS = [(re.compile(r"\s*".join(map(re.escape, label)), re.IGNORECASE), label) for label in _ALL_LABELS]


def segments(line: str) -> list[tuple[str, str]]:
    """줄 → (종류, 이름 뒤 글자) 조각들. 이름이 겹치면 긴 이름 하나만."""
    taken = [False] * len(line)
    starts: list[tuple[int, int, str]] = []
    for pattern, label in _LABEL_PATTERNS:
        for match in pattern.finditer(line):
            start, end = match.span()
            if not any(taken[start:end]):
                taken[start:end] = [True] * (end - start)
                starts.append((start, end, _KIND_OF[label]))
    starts.sort()
    return [
        (kind, line[end : starts[index + 1][0] if index + 1 < len(starts) else len(line)])
        for index, (_, end, kind) in enumerate(starts)
    ]


def _date(rest: str) -> date | None:
    match = _DATE.search(rest)
    if match is None:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _candidate_count(kind: str, rest: str) -> int:
    """조각 안에서 허용 범위에 드는 후보 수. 혈압은 수축기/이완기 한 쌍이 후보 하나라서 둘 다 맞는 쌍만 셈."""
    fields = ("systolic_bp", "diastolic_bp") if kind == "bp" else (kind,)
    raws = _BP.findall(rest) if kind == "bp" else [(raw,) for raw in _NUMBER.findall(rest)]
    checked = [
        in_range({f: to_value(f, raw) for f, raw in zip(fields, group, strict=True)}, date.max) for group in raws
    ]
    return sum(all(values[f] is not None for f in fields) for values in checked)


def _has_previous_column(lines: list[str]) -> bool:
    """이전 결과 열이 있는 종합검진 표. 숫자가 둘인 게 정상이라 후보 수로 의심하지 않음 (정정, 취소 문서는 제외)."""
    text = "\n".join(lines)
    # 정정 표시는 공백을 둔 채로 찾음 : 붙이면 "판정 정상"이 "판정정상"이 돼서 "정정"에 걸림
    return bool(_PREVIOUS_COLUMN.search("".join(text.split()))) and not _CORRECTED.search(text)


def _unlabeled_blood_pressure(found: Values, lines: list[str]) -> Values:
    """이름 줄에서 혈압을 못 찾았을 때만. 참고치를 뺀 쌍이 하나뿐일 때만 쓰고, 둘 이상이면 고르지 않음 (이전 결과일 수 있음)."""
    if found["systolic_bp"] is not None or found["diastolic_bp"] is not None:
        return {}
    above_lines = ["", *lines]
    joined = [
        f"{above_lines[i]} {line}" if _GUIDE_ONLY.fullmatch(above_lines[i]) else line for i, line in enumerate(lines)
    ]
    texts = [_REFERENCE.sub(" ", _GUIDE_AFTER.sub("", line)) for line in joined]
    pairs = {(int(high), int(low)) for text in texts for high, low in _BP_WITH_UNIT.findall(text)}
    if len(pairs) != 1:  # 범위를 벗어난 쌍도 셈 : 먼저 빼면 이번 값이 빠지고 이전 결과가 남을 수 있음
        return {}
    high, low = pairs.pop()
    values = in_range({"systolic_bp": high, "diastolic_bp": low}, date.max)
    if values["systolic_bp"] is None or values["diastolic_bp"] is None:
        return {}
    return {
        "systolic_bp": high,
        "diastolic_bp": low,
    }  # in_range는 없는 칸도 None으로 채워서 그대로 합치면 다른 값이 지워짐


def extract(lines: list[str]) -> Values:
    return extract_with_doubts(lines)[0]


def extract_with_doubts(lines: list[str]) -> tuple[Values, set[str]]:
    """정규식 값 + 값을 읽은 줄에 범위 안 후보가 2개 이상인 칸 (정정 발급의 취소값, 최종값 등).
    어느 쪽이 맞는지 정하지 않고 확인 필요로만 넘김."""
    found: Values = dict.fromkeys(FIELDS)
    doubts: set[str] = set()
    for line in lines:
        counts: Counter[str] = Counter()  # 한 줄에 같은 이름이 두 번 나와도 합쳐서 셈
        read: set[str] = set()
        for kind, rest in segments(_AFTER_MEAL.sub("식후혈당", line)):
            if kind != "date":
                rest = _REFERENCE.sub(" ", rest)
            if kind == "bp" or kind in LABELS:
                counts[kind] += _candidate_count(kind, rest)
            if kind == "date" and found["checked_on"] is None:
                found["checked_on"] = _date(rest)
            elif kind == "bp" and found["systolic_bp"] is None and (match := _BP.search(rest)):
                found["systolic_bp"] = to_value("systolic_bp", match.group(1))
                found["diastolic_bp"] = to_value("diastolic_bp", match.group(2))
                read.add(kind)
            elif kind in LABELS and found[kind] is None and (number := _NUMBER.search(rest)):
                found[kind] = to_value(kind, number.group(1))
                read.add(kind)
        for kind in read:
            if counts[kind] >= 2:
                doubts |= {"systolic_bp", "diastolic_bp"} if kind == "bp" else {kind}
    found |= _unlabeled_blood_pressure(found, lines)
    return found, set() if _has_previous_column(lines) else doubts
