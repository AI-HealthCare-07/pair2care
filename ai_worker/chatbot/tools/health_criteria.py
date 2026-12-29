"""혈압, 혈당 기준 Tool (김지연, 12/17 현영 운영 버그 "고혈압 기준이 뭐야?"). 내 기록 없이 공식 기준표만 돌려줌.

"고혈압 기준이 뭐야?", "공복혈당 정상 범위가 얼마야?"처럼 기록이 아닌 기준 질문용.
구간은 검진 화면과 같은 app/services/prediction/checkup_bands.py 기준 (질병관리청 국가건강정보포털, 고혈압 진료지침 분류).
값을 바꾸면 tests/test_chatbot_health_criteria_tool.py가 checkup_bands 함수와 경계값을 대조해서 같이 고치게 함.
내 기록이 어느 구간인지는 record_review(기록), risk_explain(검진, 관리 지수)이 맡음.
"""

from typing import ClassVar, Final, Literal

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult
from app.services.prediction.display_text import CHECKUP_ADVICE

Measure = Literal["blood_pressure", "fasting_glucose", "hba1c"]

# 항목마다 근거가 달라 따로 둠 (api.md 5-1 출처와 같게). 당화혈색소 낮은 편(4.0)은 공식 기준이 없어 병원 정상 범위 하한
BASIS: Final[dict[str, str]] = {
    "blood_pressure": "질병관리청 국가건강정보포털, 고혈압 진료지침 분류",
    "fasting_glucose": "질병관리청 국가건강정보포털 당뇨병",
    "hba1c": "질병관리청 국가건강정보포털 당뇨병, 낮은 편은 서울아산병원 정상 범위",
}

# (이름, 단위, [(구간, 범위)]). 범위 글은 검진 화면 문구(frontend/src/prediction/labels.ts)의 구간 이름과 같게
CRITERIA: Final[dict[str, tuple[str, str, list[tuple[str, str]]]]] = {
    "blood_pressure": (
        "혈압",
        "mmHg",
        [
            ("낮은 편", "수축기 90 미만 또는 이완기 60 미만"),
            ("정상", "수축기 120 미만이고 이완기 80 미만"),
            ("주의혈압", "수축기 120~129이고 이완기 80 미만"),
            ("고혈압 전단계", "수축기 130~139 또는 이완기 80~89"),
            ("고혈압 범위", "수축기 140 이상 또는 이완기 90 이상"),
            ("매우 높음", "수축기 180 이상 또는 이완기 120 이상"),
        ],
    ),
    "fasting_glucose": (
        "공복혈당",
        "mg/dL",
        [
            ("낮은 편", "70 이하 (검진 기준, 기록 알림은 70 미만)"),
            ("정상", "100 미만"),
            ("당뇨 전단계", "100~125"),
            ("당뇨 범위", "126 이상"),
        ],
    ),
    "hba1c": (
        "당화혈색소",
        "%",
        [
            ("낮은 편", "4.0 미만"),
            ("정상", "5.7 미만"),
            ("당뇨 전단계", "5.7~6.4"),
            ("당뇨 범위", "6.5 이상"),
        ],
    ),
}
NOTE: Final = "한 번 잰 값으로 정하지 않고 여러 번 잰 값과 의료진 확인이 필요해요"
# "높으면 병원 가야 해?"에 답할 말. 결과 화면 검진 안내와 같은 문구, 같은 시작점(전단계부터)
VISIT_ADVICE: Final = f"전단계 범위부터는 {CHECKUP_ADVICE}"
SEVERE_BP_ADVICE: Final = "매우 높음 범위면 가능한 빨리 진료를 받아 보세요"


class HealthCriteriaArgs(ToolArgs):
    measure: Measure


class HealthCriteriaTool:
    name: ClassVar[str] = "health_criteria"
    description: ClassVar[str] = (
        "혈압, 공복혈당, 당화혈색소의 공식 기준 구간(정상, 전단계 등)을 돌려줘요. 내 기록은 읽지 않아요. "
        "예 : '고혈압 기준이 뭐야?', '정상 혈압은 얼마야?', '공복혈당 정상 범위가 어떻게 돼?', '당화혈색소 몇부터 당뇨야?', "
        "'혈압 높으면 병원 가야 해?', '혈당 높으면 병원 가야 하는 거야?' "
        "내 기록이나 검진 값이 어느 구간인지는 record_review나 risk_explain으로 가요. "
        "measure : blood_pressure 혈압, fasting_glucose 공복혈당, hba1c 당화혈색소. "
        "돌려주는 값 : bands 구간 이름(band)과 범위(range), unit 단위, note 주의 문장, visit_advice 병원 확인 안내. "
        "bands에 없는 숫자, 병 이름, 약 얘기는 말하지 않고, 구간은 '~ 범위예요'처럼 말해요. note를 꼭 같이 말해요"
    )
    args_model: ClassVar[type[ToolArgs]] = HealthCriteriaArgs
    forbidden_phrases: ClassVar[tuple[str, ...]] = ()  # 공통 금지어(진단, 치료 등)로 충분

    async def run(self, ctx: ToolContext, args: HealthCriteriaArgs) -> ToolResult:
        # ctx는 쓰지 않음: 개인 기록과 상관없는 공식 기준표만 돌려줌
        name, unit, bands = CRITERIA[args.measure]
        facts = {
            "measure": name,
            "unit": unit,
            "bands": [{"band": band, "range": range_text} for band, range_text in bands],
            "note": NOTE,
            "visit_advice": f"{VISIT_ADVICE}. {SEVERE_BP_ADVICE}" if args.measure == "blood_pressure" else VISIT_ADVICE,
            "not_counted": [
                f"출처 : {BASIS[args.measure]}"
            ],  # 서버가 답 끝에 붙임. LLM에 넘기면 답에도 써서 두 번 나옴
        }
        return ToolResult(self.name, "ok", facts)

    def fallback_text(self, result: ToolResult) -> str:
        """답 확인에 걸렸을 때. facts 값만 이어 붙임 (숫자 대조에 다시 걸리지 않게)."""
        facts = result.facts
        bands = ", ".join(f"{b['band']} {b['range']}" for b in facts["bands"])
        return (
            f"{facts['measure']} 기준({facts['unit']})은 {bands}이에요. "  # 마지막 구간이 모두 "이상"으로 끝남
            f"{facts['note']}. {facts['visit_advice']}. {facts['not_counted'][0]}"
        )


TOOLS[HealthCriteriaTool.name] = HealthCriteriaTool()
