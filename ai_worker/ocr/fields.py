"""결과지에서 읽는 칸 8개와 4-1 범위 검사 (api.md 4-1, 4-6-3 8번)."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from pydantic import TypeAdapter, ValidationError

from app.dtos.checkup_records import (
    DiastolicBp,
    FastingGlucose,
    Hba1c,
    HdlCholesterol,
    SystolicBp,
    Triglyceride,
    WaistCm,
)

NUMBER_FIELDS: Final = (
    "systolic_bp",
    "diastolic_bp",
    "fasting_glucose",
    "waist_cm",
    "triglyceride",
    "hdl_cholesterol",
    "hba1c",
)
FIELDS: Final = ("checked_on", *NUMBER_FIELDS)
DECIMAL_FIELDS: Final = frozenset({"waist_cm", "hba1c"})  # 소수 첫째 자리, 나머지는 정수
_RANGE: Final[dict[str, TypeAdapter[Any]]] = {
    "systolic_bp": TypeAdapter(SystolicBp),
    "diastolic_bp": TypeAdapter(DiastolicBp),
    "fasting_glucose": TypeAdapter(FastingGlucose),
    "waist_cm": TypeAdapter(WaistCm),
    "triglyceride": TypeAdapter(Triglyceride),
    "hdl_cholesterol": TypeAdapter(HdlCholesterol),
    "hba1c": TypeAdapter(Hba1c),
}

MAX_DIGITS_BEFORE_POINT: Final = 5  # adjusted() 기준 (999999까지). 범위 검사는 in_range가 따로 함

Values = dict[str, Any]  # 칸 이름 → int / Decimal / date / None


def to_value(field: str, raw: Any) -> Any:
    """문자열이나 숫자를 칸 모양으로 (정수 칸에 소수가 오면 버림 대상이라 None)."""
    if raw is None:
        return None
    if field == "checked_on":
        try:
            return raw if isinstance(raw, date) else date.fromisoformat(str(raw))
        except ValueError:
            return None
    try:
        number = Decimal(str(raw).replace(",", ""))
        # 칸 값은 모두 1000 미만. "1e200000"을 int로 바꾸면 몇 초 걸려서 바꾸기 전에 버림 (#391 CodeRabbit)
        if not number.is_finite() or number.adjusted() > MAX_DIGITS_BEFORE_POINT:
            return None
        if field in DECIMAL_FIELDS:  # "1e27" 같은 값은 quantize에서 InvalidOperation → 그 칸만 비움 (#382 CodeRabbit)
            return number.quantize(Decimal("0.1")) if number == number.quantize(Decimal("0.1")) else None
        return int(number) if number == int(number) else None
    except InvalidOperation:
        return None


def in_range(values: Values, today: date) -> Values:
    """4-1 범위, 날짜(오늘 이후 불가), 수축기 > 이완기. 밖이면 그 칸만 None."""
    checked: Values = {}
    for field in FIELDS:
        value = values.get(field)
        if value is None:
            checked[field] = None
        elif field == "checked_on":
            checked[field] = value if value <= today else None
        else:
            try:
                checked[field] = _RANGE[field].validate_python(value)
            except ValidationError:
                checked[field] = None
    systolic, diastolic = checked["systolic_bp"], checked["diastolic_bp"]
    if systolic is not None and diastolic is not None and systolic <= diastolic:
        checked["systolic_bp"] = checked["diastolic_bp"] = None  # 어느 쪽이 틀렸는지 몰라서 둘 다 비움
    return checked
