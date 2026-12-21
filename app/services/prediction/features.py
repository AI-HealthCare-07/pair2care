"""예측 모델 입력 변환 — 학습(ml/)과 서빙(app/)이 같이 쓰는 한 곳 (api.md 5-0 "입력 변환", 11/23 확정).

학습 전처리와 서빙이 각자 변환을 짜면 어긋나므로 이 파일 하나만 쓴다.
ml/ 학습 코드에서도 import하므로 표준 라이브러리만 쓰고 app의 DB 모델(Tortoise)은 import하지 않는다.

입력은 국건영 코드 그대로 (survey-mapping.md). 서버는 health_profiles 값을, 학습은 국건영 원자료 값을 넣으면 됨.
- 성별: 서버 "MALE" / "FEMALE", 국건영 1 / 2 둘 다 받음
- 모르는 코드가 오면 ValueError (학습 데이터의 무응답 9 등을 조용히 바꾸지 않고 드러냄)
"""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any, Final

Number = int | float | Decimal

# 학습 범위 (variables.md 1-1). 밖이면 예측 대신 일반 안내
MIN_AGE: Final = 30
MAX_AGE: Final = 69

FAMILY_HISTORY_FIELDS: Final = (
    "father_diabetes_history",
    "mother_diabetes_history",
    "sibling_diabetes_history",
    "father_hypertension_history",
    "mother_hypertension_history",
    "sibling_hypertension_history",
)
DIABETES_FAMILY_FIELDS: Final = FAMILY_HISTORY_FIELDS[:3]
HYPERTENSION_FAMILY_FIELDS: Final = FAMILY_HISTORY_FIELDS[3:]

# 변환 전 설문 값 12개 (input_snapshot.inputs, changed_inputs 비교 대상)
# heated_tobacco(17번)는 v3(12/16)부터: smoking_current와 합쳐 모델 입력 smoking_current 하나가 됨
SURVEY_INPUT_FIELDS: Final = (
    "height_cm",
    "weight_kg",
    *FAMILY_HISTORY_FIELDS,
    "alcohol_frequency",
    "alcohol_amount",
    "smoking_current",
    "heated_tobacco",
)

# 모델 입력 12개. 순서 고정 = 모델 JSON features 순서 (계수와 같은 순서)
FEATURE_NAMES: Final = (
    "sex",
    "age",
    "bmi",
    *FAMILY_HISTORY_FIELDS,
    "alcohol_frequency",
    "alcohol_amount",
    "smoking_current",
)

SEX_CODE_BY_LABEL: Final[dict[str, int]] = {"MALE": 1, "FEMALE": 2}
FAMILY_HISTORY_CODES: Final = frozenset({0, 1, 8, 9})  # 아니요 0 / 예 1 / 형제자매 없음 8 / 모름 9
ALCOHOL_FREQUENCY_CODES: Final = frozenset({1, 2, 3, 4, 5, 6, 8})
ALCOHOL_AMOUNT_CODES: Final = frozenset({1, 2, 3, 4, 5, 8})
SMOKING_CURRENT_CODES: Final = frozenset({1, 2, 3, 8})
HEATED_TOBACCO_CODES: Final = frozenset({1, 2, 3, 8})  # 매일 1 / 가끔 2 / 과거 3 / 사용한 적 없음 8
CURRENT_USE_CODES: Final = frozenset({1, 2})  # 일반담배 BS3_1, 궐련형 전자담배 BS12_47 둘 다 매일 1, 가끔 2
NOT_APPLICABLE: Final = 8
HEATED_IN_SMOKING_SINCE: Final = 3  # 모델 v3(12/16)부터 궐련형 전자담배가 흡연에 들어감
UNKNOWN_FAMILY_AS_RATE_SINCE: Final = 4  # 모델 v4(12/21)부터 가족력 모름(9)을 0 대신 "예" 비율로 넣음
FAMILY_HISTORY_YES: Final = 1
FAMILY_HISTORY_UNKNOWN: Final = 9
# 가족력 모름(9)에 넣는 값: 그 버전 학습 대상에서 그 문항에 예/아니요로 답한 사람 중 "예" 비율 (소수 넷째 자리).
# 모름은 실제로 있을 수도 없을 수도 있는 답이라 0(없음)으로 넣으면 그 사람의 위험을 낮게 봄 (api.md 5-0).
# 당뇨 문항은 당뇨 학습 대상, 고혈압 문항은 고혈압 학습 대상에서 구함. 형제자매 없음(8)은 분모에서 뺌.
# 키 = 이 비율을 처음 쓴 모델 버전. 비율을 바꾸면 새 버전 키를 더하고 예전 키는 두어 그 버전 행이 같은 계산을 하게 함.
UNKNOWN_FAMILY_RATES_BY_VERSION: Final[dict[int, dict[str, float]]] = {
    4: {
        "father_diabetes_history": 0.1381,  # 1235 / 8945
        "mother_diabetes_history": 0.1497,  # 1356 / 9056
        "sibling_diabetes_history": 0.0793,  # 708 / 8926
        "father_hypertension_history": 0.2415,  # 1914 / 7926
        "mother_hypertension_history": 0.2761,  # 2218 / 8032
        "sibling_hypertension_history": 0.1012,  # 799 / 7896
    },
}


def calculate_age(birthday: date, surveyed_on: date) -> int:
    """설문 날짜(KST) 기준 만 나이."""
    had_birthday = (surveyed_on.month, surveyed_on.day) >= (birthday.month, birthday.day)
    return surveyed_on.year - birthday.year - (0 if had_birthday else 1)


def is_age_in_range(age: int) -> bool:
    return MIN_AGE <= age <= MAX_AGE


def to_sex_code(sex: str | int) -> int:
    """ "MALE"/"FEMALE" 또는 국건영 1/2 → 1 남 / 2 여."""
    if isinstance(sex, str):
        if sex not in SEX_CODE_BY_LABEL:
            raise ValueError(f"알 수 없는 성별: {sex!r}")
        return SEX_CODE_BY_LABEL[sex]
    if sex not in (1, 2):
        raise ValueError(f"알 수 없는 성별 코드: {sex!r}")
    return sex


def calculate_bmi(height_cm: Number, weight_kg: Number) -> float:
    """몸무게 ÷ (키/100)², 소수 첫째 자리 (키·몸무게는 모델에 따로 넣지 않음)."""
    height_m = float(height_cm) / 100
    if height_m <= 0:
        raise ValueError(f"키가 0 이하: {height_cm!r}")
    return round(float(weight_kg) / (height_m * height_m), 1)


def to_family_history_flag(code: int, unknown_rate: float | None = None) -> int | float:
    """예(1)는 1, 아니요·형제자매 없음(0·8)은 0. 모름(9)은 unknown_rate가 있으면 그 값(v4부터), 없으면 0(v3까지)."""
    check_code("가족력", code, FAMILY_HISTORY_CODES)
    if code == FAMILY_HISTORY_YES:
        return 1
    if code == FAMILY_HISTORY_UNKNOWN and unknown_rate is not None:
        return unknown_rate
    return 0


def to_alcohol_frequency(code: int) -> int:
    """비해당 8(마셔 본 적 없음) → 1(전혀), 나머지 1~6 그대로."""
    check_code("alcohol_frequency", code, ALCOHOL_FREQUENCY_CODES)
    return 1 if code == NOT_APPLICABLE else code


def to_alcohol_amount(code: int) -> int:
    """비해당 8(최근 1년 안 마심) → 0, 나머지 1~5 그대로."""
    check_code("alcohol_amount", code, ALCOHOL_AMOUNT_CODES)
    return 0 if code == NOT_APPLICABLE else code


def to_smoking_flag(smoking_code: int, heated_code: int) -> int:
    """일반담배(15번)나 궐련형 전자담배(17번)를 지금 매일, 가끔(1, 2) 하면 1, 둘 다 아니면 0 (v3, 12/16).

    액상형 전자담배(18번)는 넣지 않음 (기록만): 액상만 쓰는 사람의 당뇨, 고혈압 근거가 부족하고 국건영 검사에서도
    오즈비 구간이 1을 걸침 (prediction-story.md 6절).
    """
    check_code("smoking_current", smoking_code, SMOKING_CURRENT_CODES)
    check_code("heated_tobacco", heated_code, HEATED_TOBACCO_CODES)
    return 1 if smoking_code in CURRENT_USE_CODES or heated_code in CURRENT_USE_CODES else 0


def smoking_includes_heated(model_version: str | None) -> bool:
    """그 모델 버전의 흡연에 궐련형 전자담배(17번)가 들어가는지. v1, v2는 일반담배(15번)만 (#474 리뷰).

    예전 행을 보관 모델로 설명할 때 쓰는 기준. 버전을 모르면(None, 형식이 다름) 지금 모델로 봄.
    """
    if model_version is None:
        return True
    _, _, number = model_version.rpartition(":v")
    return not number.isdigit() or int(number) >= HEATED_IN_SMOKING_SINCE


def unknown_family_as_rate(model_version: str | None) -> bool:
    """그 모델 버전이 가족력 모름(9)을 학습 데이터의 "예" 비율로 넣는지. v1~v3는 0(없음)으로 넣음.

    예전 행을 그 행의 모델로 다시 계산할 때(5-3 비교) 쓰는 기준. 버전을 모르면(None, 형식이 다름) 지금 모델로 봄.
    """
    if model_version is None:
        return True
    _, _, number = model_version.rpartition(":v")
    return not number.isdigit() or int(number) >= UNKNOWN_FAMILY_AS_RATE_SINCE


def unknown_family_rates(model_version: str | None) -> dict[str, float] | None:
    """그 모델 버전이 가족력 모름(9)에 넣는 문항별 값. v3까지는 None(모름 = 0).

    버전을 모르면(None, 형식이 다름) 가장 최근 표. 아니면 그 버전 이하에서 가장 최근 표.
    """
    if not unknown_family_as_rate(model_version):
        return None
    latest = max(UNKNOWN_FAMILY_RATES_BY_VERSION)
    number = (model_version or "").rpartition(":v")[2]
    if not number.isdigit():
        return UNKNOWN_FAMILY_RATES_BY_VERSION[latest]
    usable = [since for since in UNKNOWN_FAMILY_RATES_BY_VERSION if since <= int(number)]
    return UNKNOWN_FAMILY_RATES_BY_VERSION[max(usable)]


def check_code(name: str, code: int, allowed: frozenset[int]) -> None:
    if code not in allowed:
        raise ValueError(f"{name}에 알 수 없는 코드: {code!r} (허용 {sorted(allowed)})")


def to_model_inputs(
    sex: str | int, age: int, survey: Mapping[str, Any], model_version: str | None = None
) -> dict[str, int | float]:
    """설문 값 12개 + 성별, 나이 → 모델 입력 12개 (FEATURE_NAMES 순서).

    model_version: 가족력 모름(9) 처리만 그 버전 규칙을 따름 (v3까지 0, v4부터 "예" 비율). None이면 지금 모델.
    흡연은 버전과 상관없이 v3 규칙(궐련형 전자담배 포함). v1, v2 행은 궐련형 값이 "사용한 적 없음"(8)으로 저장돼 같은 결과.
    """
    rates = unknown_family_rates(model_version)
    model_inputs: dict[str, int | float] = {
        "sex": to_sex_code(sex),
        "age": age,
        "bmi": calculate_bmi(survey["height_cm"], survey["weight_kg"]),
    }
    for field in FAMILY_HISTORY_FIELDS:
        model_inputs[field] = to_family_history_flag(int(survey[field]), rates[field] if rates else None)
    model_inputs["alcohol_frequency"] = to_alcohol_frequency(int(survey["alcohol_frequency"]))
    model_inputs["alcohol_amount"] = to_alcohol_amount(int(survey["alcohol_amount"]))
    model_inputs["smoking_current"] = to_smoking_flag(int(survey["smoking_current"]), int(survey["heated_tobacco"]))
    return model_inputs


def to_feature_vector(model_inputs: Mapping[str, int | float]) -> list[float]:
    """모델 입력 dict → 계수와 곱할 순서의 숫자 목록 (학습 X 행과 같은 순서)."""
    return [float(model_inputs[name]) for name in FEATURE_NAMES]


def build_input_snapshot(
    sex: str, age: int, survey: Mapping[str, Any], model_version: str | None = None
) -> dict[str, dict[str, Any]]:
    """risk_predictions.input_snapshot (api.md 5-0): 변환 전 inputs + 변환 후 model_inputs (model_version은 to_model_inputs와 같음)."""
    inputs: dict[str, Any] = {field: to_json_number(survey[field]) for field in SURVEY_INPUT_FIELDS}
    inputs["sex"] = sex
    inputs["age"] = age
    return {"inputs": inputs, "model_inputs": to_model_inputs(sex, age, survey, model_version)}


def to_json_number(value: Any) -> Any:
    """DB의 Decimal(키·몸무게)을 JSON에 넣을 수 있게 float로."""
    return float(value) if isinstance(value, Decimal) else value
