"""혈압, 혈당 기준 Tool (ai_worker/chatbot/tools/health_criteria.py). DB, LLM 없이 확인함."""

import re
import subprocess
import sys
from datetime import date, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from ai_worker.chatbot.answer_check import allowed_numbers, forbidden_hits, unknown_numbers
from ai_worker.chatbot.intent import classify_intent, is_medical
from ai_worker.chatbot.llm import INTENT_PROMPT
from ai_worker.chatbot.pipeline import facts_by_tool
from ai_worker.chatbot.tool_base import ToolContext
from ai_worker.chatbot.tools.health_criteria import CRITERIA, HealthCriteriaArgs, HealthCriteriaTool
from app.services.health_log_rules import KST
from app.services.prediction.checkup_bands import diastolic_band, fasting_glucose_band, hba1c_band, systolic_band
from app.services.prediction.display_text import CHECKUP_ADVICE

CTX = ToolContext(user_id=7, today=date(2026, 12, 17), now=datetime(2026, 12, 17, 13, 0, tzinfo=KST))
MEASURES = ["blood_pressure", "fasting_glucose", "hba1c"]


@pytest.mark.parametrize(
    ("measure", "name", "unit", "count"),
    [
        ("blood_pressure", "혈압", "mmHg", 6),
        ("fasting_glucose", "공복혈당", "mg/dL", 4),
        ("hba1c", "당화혈색소", "%", 4),
    ],
)
async def test_returns_criteria_table(measure: str, name: str, unit: str, count: int) -> None:
    result = await HealthCriteriaTool().run(CTX, HealthCriteriaArgs(measure=measure))  # type: ignore[arg-type]

    assert result.status == "ok"
    assert (result.facts["measure"], result.facts["unit"], len(result.facts["bands"])) == (name, unit, count)


@pytest.mark.parametrize(
    ("measure", "expected"),
    [
        ("blood_pressure", "질병관리청 국가건강정보포털, 고혈압 진료지침 분류"),
        ("fasting_glucose", "질병관리청 국가건강정보포털 당뇨병"),
        ("hba1c", "질병관리청 국가건강정보포털 당뇨병, 낮은 편은 서울아산병원 정상 범위"),
    ],
)
async def test_source_follows_measure_and_stays_out_of_llm(measure: str, expected: str) -> None:
    # 혈당 답에도 "고혈압 진료지침 분류"가 붙던 것 (12/23 반복 시험). 항목별 출처는 api.md 5-1과 같게
    result = await HealthCriteriaTool().run(CTX, HealthCriteriaArgs(measure=measure))  # type: ignore[arg-type]

    assert result.facts["not_counted"] == [f"출처 : {expected}"]  # 서버가 답 끝에 붙임
    # LLM이 출처를 받으면 "출처는 ...예요"라고도 써서 두 번 나옴 → LLM이 보는 facts에는 없어야 함
    assert "질병관리청" not in str(facts_by_tool([result]))


@pytest.mark.parametrize(
    ("band", "value", "expected"),
    [
        (systolic_band, 89, "LOW"),
        (systolic_band, 90, "NORMAL"),
        (systolic_band, 119, "NORMAL"),
        (systolic_band, 120, "ELEVATED"),
        (systolic_band, 129, "ELEVATED"),
        (systolic_band, 130, "PRE"),
        (systolic_band, 139, "PRE"),
        (systolic_band, 140, "HIGH"),
        (systolic_band, 179, "HIGH"),
        (systolic_band, 180, "SEVERE"),
        (diastolic_band, 59, "LOW"),
        (diastolic_band, 60, "NORMAL"),
        (diastolic_band, 79, "NORMAL"),
        (diastolic_band, 80, "PRE"),
        (diastolic_band, 89, "PRE"),
        (diastolic_band, 90, "HIGH"),
        (diastolic_band, 120, "SEVERE"),
        (fasting_glucose_band, 70, "LOW"),
        (fasting_glucose_band, 71, "NORMAL"),
        (fasting_glucose_band, 99, "NORMAL"),
        (fasting_glucose_band, 100, "PRE"),
        (fasting_glucose_band, 125, "PRE"),
        (fasting_glucose_band, 126, "HIGH"),
        (hba1c_band, 3.9, "LOW"),
        (hba1c_band, 4.0, "NORMAL"),
        (hba1c_band, 5.6, "NORMAL"),
        (hba1c_band, 5.7, "PRE"),
        (hba1c_band, 6.4, "PRE"),
        (hba1c_band, 6.5, "HIGH"),
    ],
)
def test_table_matches_checkup_bands(band: Any, value: float, expected: str) -> None:
    # Tool 표의 경계값이 검진 화면 구간(checkup_bands)과 같아야 함. 한쪽만 바뀌면 여기서 깨짐
    assert band(value).value == expected


def _is_boundary(band: Any, value: float, step: float) -> bool:
    return bool(band(value) != band(value - step) or band(value) != band(value + step))


@pytest.mark.parametrize("measure", MEASURES)
def test_numbers_in_range_text_are_real_boundaries(measure: str) -> None:
    # 범위 글은 손으로 씀 → 글 속 숫자가 모두 checkup_bands의 실제 경계값인지 (오타로 135를 쓰면 깨짐, #500 현영 리뷰)
    _, _, bands = CRITERIA[measure]
    for _, range_text in bands:
        clause_text = range_text.split("(")[0]  # 괄호 안 설명은 빼고
        if measure == "blood_pressure":
            pairs = re.findall(r"(수축기|이완기) (\d+)(?:~(\d+))?", clause_text)
            checks = [
                (systolic_band if side == "수축기" else diastolic_band, n) for side, *ns in pairs for n in ns if n
            ]
            step = 1.0
        else:
            band = fasting_glucose_band if measure == "fasting_glucose" else hba1c_band
            checks = [(band, n) for n in re.findall(r"\d+(?:\.\d+)?", clause_text)]
            step = 1.0 if measure == "fasting_glucose" else 0.1
        assert checks, range_text
        for band_of, number in checks:
            assert _is_boundary(band_of, float(number), step), (measure, range_text, number)


@pytest.mark.parametrize("measure", MEASURES)
async def test_fallback_passes_answer_check(measure: str) -> None:
    tool = HealthCriteriaTool()
    result = await tool.run(CTX, HealthCriteriaArgs(measure=measure))  # type: ignore[arg-type]
    text = tool.fallback_text(result)

    assert "출처 : 질병관리청" in text and result.facts["note"] in text
    assert "이상이에요. " in text  # "126 이상예요"로 나오던 것
    # LLM 답이 막혀도 병원 확인 안내는 나가야 함 (#593 CodeRabbit). 기본 문장은 300자 확인(OUT-1)을 다시 안 거침
    assert result.facts["visit_advice"] in text
    assert unknown_numbers(text, allowed_numbers([result.facts])) == []
    assert forbidden_hits(text, [tool.name], tool.forbidden_phrases) == []


@pytest.mark.parametrize("raw", [{}, {"measure": "weight"}, {"measure": "hba1c", "user_id": 1}])
def test_args_reject_values_outside_allow_list(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        HealthCriteriaArgs.model_validate(raw)


@pytest.mark.parametrize("question", ["고혈압 기준이 뭐야?", "정상 혈압은 얼마야?", "당화혈색소 몇부터 당뇨야?"])
async def test_criteria_questions_are_not_medical_in_rules(question: str) -> None:
    # 12/17 현영 운영 버그 : 규칙은 정상이었고 하이쿠가 MEDICAL로 보냄 → 분류 프롬프트 예시로 고침
    assert not is_medical(question)
    assert await classify_intent(question) == "HEALTH_RECORD"


@pytest.mark.parametrize(
    "question",
    ["혈압 높으면 병원 가야 해?", "혈당높으면 병원가야하는거야??", "당화혈색소가 높으면 병원에 가 봐야 하나?"],
)
async def test_visit_questions_go_to_criteria_not_medical(question: str) -> None:
    # 12/22 운영 : 같은 질문이 약 상담 문장과 기준 답으로 갈림 → 분류 프롬프트 예시로 고침
    assert await classify_intent(question) == "HEALTH_RECORD"
    assert f"\n{question} → HEALTH_RECORD\n" in INTENT_PROMPT.read_text(encoding="utf-8")


@pytest.mark.parametrize("measure", MEASURES)
async def test_visit_advice_matches_result_screen(measure: str) -> None:
    facts = (await HealthCriteriaTool().run(CTX, HealthCriteriaArgs(measure=measure))).facts  # type: ignore[arg-type]

    assert CHECKUP_ADVICE in facts["visit_advice"]
    # 빨리 진료를 권하는 말은 "매우 높음" 구간이 있는 혈압에만
    assert ("가능한 빨리 진료를" in facts["visit_advice"]) == (measure == "blood_pressure")
    assert forbidden_hits(facts["visit_advice"], ["health_criteria"], []) == []


def test_tools_package_import_registers_health_criteria() -> None:
    code = "import ai_worker.chatbot.tools; from ai_worker.chatbot.tool_base import TOOLS; assert 'health_criteria' in TOOLS"
    subprocess.run([sys.executable, "-c", code], check=True)
