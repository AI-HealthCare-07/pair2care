"""검진 수치 항목별 구간 (api.md 5-1·5-2 checkup_bands, 12/1)."""

from datetime import date
from decimal import Decimal

import pytest

from app.services.prediction.checkup_bands import (
    BANDS_VERSION,
    BloodPressureBand,
    GlucoseBand,
    build_checkup_bands,
    fasting_glucose_band,
    hba1c_band,
)
from app.services.prediction.criteria import CheckupValues

CHECKED_ON = date(2026, 11, 20)


def bp_band(systolic: int | None, diastolic: int | None) -> str | None:
    bands = build_checkup_bands(CheckupValues(checked_on=CHECKED_ON, systolic_bp=systolic, diastolic_bp=diastolic))
    return bands["blood_pressure"]["band"] if bands["blood_pressure"] else None


@pytest.mark.parametrize(
    ("systolic", "diastolic", "expected"),
    [
        (70, 40, BloodPressureBand.LOW),  # 전엔 "정상"
        (89, 70, BloodPressureBand.LOW),  # 수축기 90 미만
        (100, 59, BloodPressureBand.LOW),  # 이완기 60 미만 ("또는")
        (90, 60, BloodPressureBand.NORMAL),
        (119, 79, BloodPressureBand.NORMAL),
        (125, 78, BloodPressureBand.ELEVATED),  # 주의혈압 (전엔 "정상")
        (125, 80, BloodPressureBand.PRE),  # 120–129라도 이완기 80 이상이면 전단계
        (130, 70, BloodPressureBand.PRE),
        (118, 89, BloodPressureBand.PRE),
        (140, 70, BloodPressureBand.HIGH),
        (150, 55, BloodPressureBand.HIGH),  # 섞이면 높은 쪽
        (110, 55, BloodPressureBand.LOW),  # 낮음이 정상보다 앞
        (179, 119, BloodPressureBand.HIGH),
        (180, 80, BloodPressureBand.SEVERE),
        (150, 120, BloodPressureBand.SEVERE),  # 180/120 (질병관리청, 180/110 아님)
        (190, 115, BloodPressureBand.SEVERE),
    ],
)
def test_blood_pressure_band(systolic: int, diastolic: int, expected: BloodPressureBand) -> None:
    assert bp_band(systolic, diastolic) == expected


def test_one_side_blood_pressure_uses_given_value_only() -> None:
    # 수축기만 넣으면 수축기로만 (화면은 "수축기 혈압은 …")
    bands = build_checkup_bands(CheckupValues(checked_on=CHECKED_ON, systolic_bp=115))
    assert bands["blood_pressure"] == {"band": "NORMAL", "systolic_bp": "NORMAL", "diastolic_bp": None}
    assert bp_band(None, 85) == BloodPressureBand.PRE
    assert bp_band(None, None) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (50, GlucoseBand.LOW),
        (70, GlucoseBand.LOW),
        (71, GlucoseBand.NORMAL),
        (99, GlucoseBand.NORMAL),
        (100, GlucoseBand.PRE),
        (125, GlucoseBand.PRE),
        (126, GlucoseBand.HIGH),
    ],
)
def test_fasting_glucose_band(value: int, expected: GlucoseBand) -> None:
    assert fasting_glucose_band(value) == expected  # 저혈당은 70 이하 (포털 "약 70 이하")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("3.9", GlucoseBand.LOW),
        ("4.0", GlucoseBand.NORMAL),
        ("5.6", GlucoseBand.NORMAL),
        ("5.7", GlucoseBand.PRE),
        ("6.4", GlucoseBand.PRE),
        ("6.5", GlucoseBand.HIGH),
    ],
)
def test_hba1c_band(value: str, expected: GlucoseBand) -> None:
    assert hba1c_band(Decimal(value)) == expected
    assert hba1c_band(float(value)) == expected  # float 5.7도 같게


def test_bands_only_for_given_values() -> None:
    # 공복혈당만 넣으면 공복혈당만 (안 잰 당화혈색소는 null → 화면이 정상이라고 하지 않음)
    bands = build_checkup_bands(CheckupValues(checked_on=CHECKED_ON, fasting_glucose=92))
    assert bands == {
        "checked_on": "2026-11-20",
        "bands_version": BANDS_VERSION,
        "blood_pressure": None,
        "fasting_glucose": "NORMAL",
        "hba1c": None,
    }
