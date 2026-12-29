"""예측 화면 문구를 서버에도 둠 (api.md 5-3, docs/chatbot-common-frame.md 요인 문장 위치).

챗봇 위험도 Tool(risk_explain)이 화면과 같은 문장을 말하게 하려는 것. 문구 원본은 프론트
frontend/src/prediction/labels.ts, healthAge.ts, frontend/src/records/riskTrend.ts.
화면이 이 문구를 쓰게 바뀌기 전까지는 한쪽을 고치면 다른 쪽도 같은 PR에서 고친다.
"""

import math
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Final

from app.services.prediction.features import NOT_APPLICABLE, smoking_includes_heated
from app.services.survey.questions import QUESTIONS, is_not_applicable_code

DISEASE_LABEL: Final = {"DIABETES": "당뇨", "HYPERTENSION": "고혈압"}

# 점수 이름 (labels.ts INDEX_NAME, INDEX_NAME_BY_DISEASE). 복지부 비의료 건강관리서비스 가이드라인(2차) 20쪽
# "발병위험도 등 … 다른 용어로 대체 필요"로 "위험도"를 바꿈 (12/14 팀 결정). 복지부 답이 안 된다면 여기와 labels.ts만 고침
# (챗봇 질문 분류, 금지어, Tool 설명도 이 상수를 씀). 받침 없는 이름만: 문장에 조사(가, 를, 는)가 붙어 있음
INDEX_NAME: Final = "관리 지수"  # 두 질환을 같이 말할 때
INDEX_NAME_BY_DISEASE: Final = {"DIABETES": "혈당 관리 지수", "HYPERTENSION": "혈압 관리 지수"}

# 단계 글자와 단계별 한 줄 (labels.ts LEVEL_LABEL, LEVEL_MESSAGE)
LEVEL_LABEL: Final = {"LOW": "낮음", "CAUTION": "주의", "HIGH": "높음"}
LEVEL_MESSAGE: Final = {
    "LOW": "상대적으로 낮은 편이에요",
    "CAUTION": "생활습관을 조금씩 바꿔 보면 좋아요",
    "HIGH": "보건소나 병원에서 한 번 확인해 보길 권해요",
}
# 모델 HIGH + 그 질환 검진 기준표 LOW일 때 단계 한 줄 (api.md 5-1)
HIGH_MESSAGE_WITH_NORMAL_CHECKUP: Final = (
    "최근 검진 수치는 전단계 기준 아래예요. 다만 지금 습관이 이어지면 위험이 높아질 수 있어요"
)
# 예측 모델을 만든 자료의 출처 (labels.ts KNHANES_SOURCE_NOTICE). 질병관리청 회신(12/14) 공개 조건, 복지부 가이드라인 출처 명시
KNHANES_SOURCE_NOTICE: Final = "질병관리청 국민건강영양조사(2022-2024) 결과로 계산한 참고 정보예요"

# 요인 문장 14개 (labels.ts FACTOR_TEXT). 가족력은 질환 상관없이 누구의 가족력인지만
_FACTOR_TEXT: Final = {
    "bmi": {"UP": "체중(BMI)이 같은 성별 평균보다 높아요", "DOWN": "체중(BMI)이 같은 성별 평균보다 낮아요"},
    "father": {"UP": "아버지 가족력이 있어요", "DOWN": "아버지 가족력이 없어요"},
    "mother": {"UP": "어머니 가족력이 있어요", "DOWN": "어머니 가족력이 없어요"},
    "sibling": {"UP": "형제자매 가족력이 있어요", "DOWN": "형제자매 가족력이 없어요"},
    "alcohol_frequency": {
        "UP": "술 마시는 횟수가 같은 성별 평균보다 많아요",
        "DOWN": "술 마시는 횟수가 같은 성별 평균보다 적어요",
    },
    "alcohol_amount": {
        "UP": "한 번에 마시는 양이 같은 성별 평균보다 많아요",
        "DOWN": "술 마시는 양이 같은 성별 평균보다 적어요",
    },
    "smoking_current": {
        "UP": "지금 담배(궐련형 전자담배 포함)를 피워요",
        "DOWN": "지금 담배(궐련형 전자담배 포함)를 피우지 않아요",
    },
}
# v1, v2 행은 일반담배만 흡연으로 셌음 → 궐련형만 쓰는 사람에게 "궐련형 포함 안 피워요"가 되지 않게 (labels.ts CIGARETTE_ONLY_TEXT)
_CIGARETTE_ONLY_TEXT: Final = {"UP": "지금 일반담배를 피워요", "DOWN": "지금 일반담배를 피우지 않아요"}
# years가 null인 요인(같은 성별 평균을 못 쓴 옛 행)은 체중, 음주 3개만 옛 평균 기준 문장 (labels.ts LEGACY_AVERAGE_TEXT)
_LEGACY_AVERAGE_TEXT: Final = {
    "bmi": {"UP": "체중(BMI)이 평균보다 높아요", "DOWN": "체중(BMI)이 평균보다 낮아요"},
    "alcohol_frequency": {"UP": "술 마시는 횟수가 평균보다 많아요", "DOWN": "술 마시는 횟수가 평균보다 적어요"},
    "alcohol_amount": {"UP": "한 번에 마시는 양이 평균보다 많아요", "DOWN": "술 마시는 양이 평균보다 적어요"},
}
_FAMILY_FEATURE: Final = re.compile(r"(father|mother|sibling)_(diabetes|hypertension)_history")

# 건강 나이 비교 문장 (healthAge.ts COMPARE_TEXT)
_COMPARE_TEXT: Final = {
    "SIMILAR": "실제 나이와 비슷한 수준이에요",
    "HIGHER": "실제 나이보다 높게 나왔어요",
    "LOWER": "실제 나이보다 낮게 나왔어요",
}
# 지수는 낮음인데 건강 나이는 실제보다 높을 때, 둘이 왜 다른지 (labels.ts LOW_BUT_OLDER_NOTE, #590)
LOW_BUT_OLDER_NOTE: Final = (
    f"{INDEX_NAME}는 낮은 편이지만, 같은 나이와 성별의 평균보다는 높아서 건강 나이가 높게 나왔어요"
)

# 지난번과 비교 첫 줄 (riskTrend.ts CHANGE_TITLE, UP은 12/9 성은 확정: 낮아졌을 때와 같은 모양)
_CHANGE_TITLE: Final = {
    "DOWN": f"지난번보다 {INDEX_NAME}가 낮아졌어요.",
    "UP": f"지난번보다 {INDEX_NAME}가 높아졌어요.",
}

# 달라진 응답 이름 (riskTrend.ts INPUT_NAME, 설문 값 12개)
_INPUT_NAME: Final = {
    "height_cm": "키",
    "weight_kg": "체중",
    "father_diabetes_history": "아버지 당뇨",
    "mother_diabetes_history": "어머니 당뇨",
    "sibling_diabetes_history": "형제자매 당뇨",
    "father_hypertension_history": "아버지 고혈압",
    "mother_hypertension_history": "어머니 고혈압",
    "sibling_hypertension_history": "형제자매 고혈압",
    "alcohol_frequency": "술 마시는 횟수",
    "alcohol_amount": "한 번에 마시는 양",
    "smoking_current": "일반담배",
    "heated_tobacco": "궐련형 전자담배",
}
_UNIT: Final = {"height_cm": "cm", "weight_kg": "kg"}
# 설문 보기 글 (questions.py). 화면 보기(definition.ts)와 같은 글
_OPTION_LABEL: Final[dict[str, dict[Any, str]]] = {
    question["field"]: {option["value"]: option["label"] for option in question["options"]}
    for question in QUESTIONS
    if question.get("options")
}
# 건너뛴 문항의 비해당 8은 보기에 없어서 따로 (features.py 변환 docstring과 같은 뜻)
_NOT_APPLICABLE_LABEL: Final = {
    "alcohol_frequency": "마셔 본 적 없음",
    "alcohol_amount": "최근 1년 안 마심",
    "smoking_current": "피운 적 없음",
}

# 마이 "내 건강 정보"에서 보기에도, 비해당 글에도 없는 건너뛴 값 (profileSummary.ts answerText)
NOT_APPLICABLE_DEFAULT_TEXT: Final = "해당 없음"
NO_ANSWER_TEXT: Final = "응답 없음"
_QUESTION_UNIT: Final[dict[str, str]] = {question["field"]: question.get("unit", "") for question in QUESTIONS}

# 검진 줄 (labels.ts BLOOD_PRESSURE_BAND_TEXT, GLUCOSE_BAND_TEXT, api.md 5-1)
BLOOD_PRESSURE_BAND_TEXT: Final = {
    "LOW": "혈압은 낮은 편이에요. 어지럼 같은 증상이 있으면 확인해 보세요",
    "NORMAL": "혈압은 정상 범위예요",
    "ELEVATED": "혈압은 주의혈압 범위예요",
    "PRE": "혈압은 고혈압 전단계 범위예요",
    "HIGH": "혈압은 고혈압 범위예요",
    "SEVERE": "혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요",
}
GLUCOSE_BAND_TEXT: Final = {
    "fasting_glucose": {
        "LOW": "공복혈당은 낮은 편이에요. 어지럼이나 식은땀 같은 증상이 있으면 확인해 보세요",
        "NORMAL": "공복혈당은 정상 범위예요",
        "PRE": "공복혈당은 당뇨 전단계 범위예요",
        "HIGH": "공복혈당은 당뇨 범위예요",
    },
    "hba1c": {
        "LOW": "당화혈색소는 낮게 나왔어요. 다른 수치와 같이 확인해 보세요",
        "NORMAL": "당화혈색소는 정상 범위예요",
        "PRE": "당화혈색소는 당뇨 전단계 범위예요",
        "HIGH": "당화혈색소는 당뇨 범위예요",
    },
}

# 점수를 보여 줄 수 없을 때 (챗봇 위험도 Tool no_data, 12/9 성은 확정. #321 화면 문장과 같음)
NO_DATA_TEXT: Final = {
    "MANAGED_DISEASE": f"이미 진단받은 질환은 {INDEX_NAME}를 보여 드리지 않아요. 담당 의료진과 꾸준히 관리해 보세요.",
    "PREGNANT": f"임신 중에는 몸 상태가 달라져 {INDEX_NAME}가 정확하지 않아요. 담당 의료진과 먼저 상의해 주세요.",
    "AGE_OUT_OF_RANGE": (
        f"입력하신 나이에서는 {INDEX_NAME}를 보여 드리기 어려워요. {INDEX_NAME}는 만 30~69세를 대상으로 만들었어요."
    ),
    "NO_SURVEY": f"아직 설문 기록이 없어요. 설문을 하면 {INDEX_NAME}를 볼 수 있어요.",
    # 화면 MISSING/FAILED 카드와 같은 경우(예측 행이 없음). "계산" 대신 사용자 말로 (12/9 규칙, 12/12 추가)
    "PREDICTION_MISSING": f"이번에는 {INDEX_NAME} 결과를 만들지 못했어요. 결과 화면에서 다시 시도해 볼 수 있어요.",
}
# 두 질환 중 하나만 결과가 없을 때 그 질환 한 줄 (챗봇 not_counted, 12/12). 화면은 카드 제목이 질환 이름이라 문장에 질환을 붙임
_TOPIC: Final = {"DIABETES": "당뇨는", "HYPERTENSION": "고혈압은"}
_NOT_SHOWN_TEXT: Final = {
    "MANAGED_DISEASE": f"이미 진단받은 질환이라 {INDEX_NAME}를 보여 드리지 않아요. 담당 의료진과 꾸준히 관리해 보세요.",
    "PREDICTION_MISSING": f"이번에는 {INDEX_NAME} 결과를 만들지 못했어요.",
}
# 병원 권유 줄 (labels.ts CHECKUP_ADVICE, 단계 HIGH 한 줄과 같은 글)
CHECKUP_ADVICE: Final = LEVEL_MESSAGE["HIGH"]


def factor_text(feature: str, direction: str, years: int | None, model_version: str | None = None) -> str | None:
    """요인 한 개의 문장. years가 None이면 옛 평균 기준 문장(체중, 음주만). 모르는 feature는 None.

    흡연은 그 행 모델 버전 기준: v1, v2는 일반담배만, v3부터 궐련형 전자담배 포함 (#474 리뷰).
    """
    family = _FAMILY_FEATURE.fullmatch(feature)
    key = family.group(1) if family else feature
    if key == "smoking_current" and not smoking_includes_heated(model_version):
        return _CIGARETTE_ONLY_TEXT.get(direction)
    if years is None and key in _LEGACY_AVERAGE_TEXT:
        return _LEGACY_AVERAGE_TEXT[key].get(direction)
    return _FACTOR_TEXT.get(key, {}).get(direction)


def years_text(years: float | None) -> str | None:
    """가감 나이 구간 (labels.ts yearsText): 5 → "+5~9살", -2 → "−1~4살"(U+2212), 23 → "+20살 이상". 0, None은 None."""
    if years is None or not math.isfinite(years):
        return None
    size = math.floor(abs(years) + 0.5)  # 프론트 Math.round와 같게 (0.5는 올림)
    if size == 0:
        return None
    sign = "+" if years > 0 else "−"
    if size <= 4:
        return f"{sign}1~4살"
    if size <= 9:
        return f"{sign}5~9살"
    if size <= 19:
        return f"{sign}10~19살"
    return f"{sign}20살 이상"


def health_age_text(health_age: Mapping[str, Any] | None) -> tuple[str, str] | None:
    """건강 나이 (수준, 비교 문장) (healthAge.ts healthAgeLine). 예: ("50대 수준", "실제 나이보다 높게 나왔어요")."""
    if not health_age:
        return None
    out_of_range = health_age.get("out_of_range")
    decade = health_age.get("decade")
    if out_of_range == "BELOW":
        return "30세 미만 수준", _COMPARE_TEXT["LOWER"]
    if out_of_range == "ABOVE":
        return "69세 초과 수준", _COMPARE_TEXT["HIGHER"]
    if decade is None:
        return None
    actual_decade = int(health_age["actual_age"]) // 10 * 10
    compare = "SIMILAR" if decade == actual_decade else "HIGHER" if decade > actual_decade else "LOWER"
    return f"{decade}대 수준", _COMPARE_TEXT[compare]


def low_but_older_note(level: str, health_age: Mapping[str, Any] | None) -> str | None:
    """지수가 낮음이고 건강 나이가 실제보다 높을 때만 이유 한 줄 (healthAge.ts isLowButOlder). 아니면 None."""
    age = health_age_text(health_age)
    if level != "LOW" or age is None or age[1] != _COMPARE_TEXT["HIGHER"]:
        return None
    return LOW_BUT_OLDER_NOTE


def change_title(change: str | None) -> str | None:
    """5-3 previous.change → 첫 줄. SAME, None은 None (문구 없음)."""
    if change is None:
        return None
    return _CHANGE_TITLE.get(change)


def _number_text(value: Any) -> str:
    """80.0 → "80", 78.2 → "78.2" (프론트 숫자 표시와 같게)."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _answer_text(feature: str, value: Any) -> str:
    """설문 값 하나를 보기 글로. 보기가 없는 키, 체중은 숫자 + 단위."""
    if value is None:
        return "응답 없음"
    if value == NOT_APPLICABLE and feature in _NOT_APPLICABLE_LABEL:
        return _NOT_APPLICABLE_LABEL[feature]
    label = _OPTION_LABEL.get(feature, {}).get(value)
    if label is not None:
        return label
    return f"{_number_text(value)}{_UNIT.get(feature, '')}"


def changed_input_text(feature: str, before: Any, after: Any) -> str | None:
    """달라진 응답 한 줄: "체중 80 → 78.2kg", "술 마시는 횟수 월 1회 정도 → 주 2~3회". 모르는 항목은 None."""
    name = _INPUT_NAME.get(feature)
    if name is None:
        return None
    before_text = _answer_text(feature, before)
    after_text = _answer_text(feature, after)
    unit = _UNIT.get(feature)
    if unit and before_text.endswith(unit):
        before_text = before_text[: -len(unit)]  # 숫자 항목은 단위를 뒤에 한 번만
    return f"{name} {before_text} → {after_text}"


def blood_pressure_text(blood_pressure: Mapping[str, Any]) -> str:
    """5-2 checkup_bands.blood_pressure 한 줄. 한쪽만 넣었으면 "수축기 혈압은 …"처럼 넣은 값 이름으로."""
    text = BLOOD_PRESSURE_BAND_TEXT[blood_pressure["band"]]
    has_systolic = blood_pressure.get("systolic_bp") is not None
    has_diastolic = blood_pressure.get("diastolic_bp") is not None
    if has_systolic and has_diastolic:
        return text
    name = "수축기 혈압" if has_systolic else "이완기 혈압"
    return name + text[len("혈압") :]


def not_shown_text(disease: str, reason: str) -> str:
    """한 질환만 결과가 없을 때 그 질환 한 줄. 예: "고혈압은 이미 진단받은 질환이라 관리 지수를 보여 드리지 않아요. …"."""
    return f"{_TOPIC[disease]} {_NOT_SHOWN_TEXT[reason]}"


def level_message(model_level: str, checkup_level: str | None) -> str:
    """단계 한 줄 (view.ts levelMessage): 모델 HIGH + 그 질환 검진 기준표 LOW면 병원 권유 대신 HIGH_MESSAGE_WITH_NORMAL_CHECKUP."""
    if model_level == "HIGH" and checkup_level == "LOW":
        return HIGH_MESSAGE_WITH_NORMAL_CHECKUP
    return LEVEL_MESSAGE[model_level]


def checkup_lines(disease: str, bands: Mapping[str, Any] | None) -> list[str]:
    """그 질환의 검진 줄 (view.ts checkupLines). 고혈압 = 혈압 한 줄, 당뇨 = 넣은 값마다(공복혈당 → 당화혈색소)."""
    if not bands:
        return []
    if disease == "HYPERTENSION":
        blood_pressure = bands.get("blood_pressure")
        return [blood_pressure_text(blood_pressure)] if blood_pressure else []
    return [GLUCOSE_BAND_TEXT[key][bands[key]] for key in ("fasting_glucose", "hba1c") if bands.get(key)]


def shows_checkup_advice(
    disease: str, checkup_level: str | None, model_level: str | None, bands: Mapping[str, Any] | None
) -> bool:
    """병원 권유 줄을 붙일지 (view.ts shouldShowAdvice).

    그 질환 기준표가 CAUTION, HIGH일 때만. 모델도 HIGH면 단계 한 줄과 같은 말이라 생략,
    고혈압 SEVERE면 "가능한 빨리 진료를"이 이미 있어서 생략.
    """
    if checkup_level is None or checkup_level == "LOW" or model_level == "HIGH":
        return False
    blood_pressure = (bands or {}).get("blood_pressure") or {}
    return not (disease == "HYPERTENSION" and blood_pressure.get("band") == "SEVERE")


def survey_answer_text(field: str, value: Any) -> str:
    """설문 답 하나를 마이 "내 건강 정보"와 같은 글로 (profileSummary.ts answerText와 같은 순서).

    보기에 있으면 보기 문구(6, 9번 8 "형제자매 없음", 17, 18번 8 "사용한 적 없음"은 진짜 보기), 건너뛴 값이면 비해당 글
    (보기 문항은 8, 숫자 문항은 888. 숫자 문항의 8은 "8개비" 같은 진짜 답), 숫자는 값 + 단위, 빈칸은 "응답 없음".
    """
    if value is None:
        return NO_ANSWER_TEXT
    options = _OPTION_LABEL.get(field)
    if options is not None and value in options:
        return options[value]
    if is_not_applicable_code(field, value):  # 건너뛴 코드는 questions.py 한 곳에서 (보기 문항 8, 16번 888)
        return _NOT_APPLICABLE_LABEL.get(field, NOT_APPLICABLE_DEFAULT_TEXT)
    number = float(value) if isinstance(value, Decimal) else value
    return f"{_number_text(number)}{_QUESTION_UNIT.get(field, '')}"


def checkup_date_text(checked_on: str) -> str:
    """검진 날짜 "2026-05-10" → "2026년 5월 10일" (챗봇 숫자 대조가 날짜 단위는 건너뜀. 화면은 "2026.05.10")."""
    year, month, day = (int(part) for part in checked_on.split("-"))
    return f"{year}년 {month}월 {day}일"
