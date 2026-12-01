"""검진 수치 항목별 구간 (api.md 5-1·5-2 checkup_bands, 12/1 팀 결정).

질환 level(기준표 행)은 병원 권유·대사증후군용으로 그대로 두고, 화면이 "넣은 값마다" 말할 수 있게
항목마다 구간 코드를 따로 줌. 기준값은 서버 한 곳에만 둠 (화면은 코드에 문구만 붙임, 12/1 지연·현지).

기준: 질병관리청 국가건강정보포털(고혈압·저혈압·당뇨), 2022·2026 고혈압 진료지침 분류 (12/1 성은 원문 확인).
- 혈압: 낮음 수축기 90 미만 또는 이완기 60 미만 / 정상 120 미만 그리고 80 미만 / 주의 120–129 그리고 80 미만
  / 전단계 130–139 또는 80–89 / 고혈압 140 또는 90 이상 / 매우 높음 180 또는 120 이상
  섞이면 높은 쪽: 매우 높음 → 고혈압 → 전단계 → 주의 → 낮음 → 정상 (150/55는 고혈압, 110/55는 낮음)
- 공복혈당: 낮음 70 이하 / 정상 100 미만 / 전단계 100–125 / 당뇨 범위 126 이상
- 당화혈색소: 낮음 4.0 미만(대학병원 정상 범위 하한) / 정상 5.7 미만 / 전단계 5.7–6.4 / 당뇨 범위 6.5 이상
DB·모델과 상관없는 순수 함수만 둠.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Any

from app.services.prediction.criteria import CheckupValues, Number

BANDS_VERSION = "2026-12-01"


def _dec(value: Number) -> Decimal:
    # float 5.7과 Decimal("5.7") 비교가 어긋나지 않게 문자열을 거침 (criteria.to_decimal과 같은 이유)
    return value if isinstance(value, Decimal) else Decimal(str(value))


class BloodPressureBand(StrEnum):
    LOW = "LOW"  # 낮은 편
    NORMAL = "NORMAL"
    ELEVATED = "ELEVATED"  # 주의혈압 (수축기 120–129, 이완기 80 미만)
    PRE = "PRE"  # 고혈압 전단계
    HIGH = "HIGH"  # 고혈압 범위
    SEVERE = "SEVERE"  # 매우 높음 (180 또는 120 이상)


class GlucoseBand(StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    PRE = "PRE"  # 당뇨 전단계
    HIGH = "HIGH"  # 당뇨 범위


# 섞였을 때 어느 쪽을 말할지 (앞이 먼저, 12/1 성은)
BP_PRIORITY = (
    BloodPressureBand.SEVERE,
    BloodPressureBand.HIGH,
    BloodPressureBand.PRE,
    BloodPressureBand.ELEVATED,
    BloodPressureBand.LOW,
    BloodPressureBand.NORMAL,
)


def systolic_band(value: Number) -> BloodPressureBand:
    """수축기 하나만 본 구간. 120–129는 이완기를 모르면 주의혈압 (이완기 80 이상이면 합칠 때 전단계가 이김)."""
    v = _dec(value)
    if v >= 180:
        return BloodPressureBand.SEVERE
    if v >= 140:
        return BloodPressureBand.HIGH
    if v >= 130:
        return BloodPressureBand.PRE
    if v >= 120:
        return BloodPressureBand.ELEVATED
    if v < 90:
        return BloodPressureBand.LOW
    return BloodPressureBand.NORMAL


def diastolic_band(value: Number) -> BloodPressureBand:
    v = _dec(value)
    if v >= 120:
        return BloodPressureBand.SEVERE
    if v >= 90:
        return BloodPressureBand.HIGH
    if v >= 80:
        return BloodPressureBand.PRE
    if v < 60:
        return BloodPressureBand.LOW
    return BloodPressureBand.NORMAL


def combine_blood_pressure(bands: list[BloodPressureBand]) -> BloodPressureBand:
    """넣은 값의 구간 중 BP_PRIORITY에서 가장 앞선 것."""
    return min(bands, key=BP_PRIORITY.index)


def glucose_band(
    value: Number, low_max: Decimal, pre_min: Decimal, high_min: Decimal, low_inclusive: bool
) -> GlucoseBand:
    v = _dec(value)
    if v >= high_min:
        return GlucoseBand.HIGH
    if v >= pre_min:
        return GlucoseBand.PRE
    if v < low_max or (low_inclusive and v == low_max):
        return GlucoseBand.LOW
    return GlucoseBand.NORMAL


def fasting_glucose_band(value: Number) -> GlucoseBand:
    return glucose_band(value, Decimal("70"), Decimal("100"), Decimal("126"), low_inclusive=True)  # 70 이하


def hba1c_band(value: Number) -> GlucoseBand:
    return glucose_band(value, Decimal("4.0"), Decimal("5.7"), Decimal("6.5"), low_inclusive=False)  # 4.0 미만


def build_checkup_bands(checkup: CheckupValues) -> dict[str, Any]:
    """5-2 checkup_bands. 넣은 값만 구간을 주고, 안 넣은 값은 null (화면은 넣은 값마다 한 줄).

    blood_pressure.band는 넣은 쪽(한쪽만이어도)으로 합친 구간 → 혈압 한 줄 문구는 이걸로,
    한쪽만 넣었으면 화면이 "수축기 혈압은 …"처럼 넣은 값 이름을 붙임.
    """
    systolic = systolic_band(checkup.systolic_bp) if checkup.systolic_bp is not None else None
    diastolic = diastolic_band(checkup.diastolic_bp) if checkup.diastolic_bp is not None else None
    given = [band for band in (systolic, diastolic) if band is not None]
    blood_pressure = (
        {
            "band": combine_blood_pressure(given).value,
            "systolic_bp": systolic.value if systolic else None,
            "diastolic_bp": diastolic.value if diastolic else None,
        }
        if given
        else None
    )
    return {
        "checked_on": checkup.checked_on.isoformat(),
        "bands_version": BANDS_VERSION,
        "blood_pressure": blood_pressure,
        "fasting_glucose": (
            fasting_glucose_band(checkup.fasting_glucose).value if checkup.fasting_glucose is not None else None
        ),
        "hba1c": hba1c_band(checkup.hba1c).value if checkup.hba1c is not None else None,
    }
