"""전국 건강통계 Tool (김지연, 12/18). "한국 성인 흡연율은?"처럼 기록이 아닌 전국, 시도 통계 질문용.

근거는 ai_worker/resources/national_health_stats.json 하나 (질병관리청 2024 지역건강통계 한눈에 보기(요약), 공공누리 제1유형).
12/11 운영엔 벡터 DB를 안 쓰기로 해서 RAG 대신 PDF 표를 JSON으로 옮겨 지표, 연도, 시도로 꺼냄 (숫자 정확, 비용 없음).
전국 값은 258개 시군구 중앙값, 시도 값은 시도 평균값 (PDF 일러두기). 내 설문 답과 비교는 survey_answers와 같이 불러 답함.
진단 경험률, 치료율 지표는 안 넣음 : 공통 금지어(진단, 치료)에 걸리고 약 상담과 헷갈림
"""

import json
from pathlib import Path
from typing import Any, ClassVar, Final, Literal

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult

DATA_FILE: Final = Path(__file__).resolve().parents[2] / "resources" / "national_health_stats.json"
DATA: Final[dict[str, Any]] = json.loads(DATA_FILE.read_text(encoding="utf-8"))
INDICATORS: Final[dict[str, Any]] = DATA["indicators"]

Indicator = Literal[
    "current_smoking",
    "tobacco_product_use",
    "monthly_drinking",
    "high_risk_drinking",
    "moderate_physical_activity",
    "walking",
    "healthy_lifestyle",
    "obesity",
    "weight_control_attempt",
    "breakfast",
    "nutrition_label_use",
    "stress",
    "depression",
    "self_rated_health",
    "bp_awareness",
    "glucose_awareness",
    "unknown",  # 목록에 없는 지표 (고혈압 진단 경험률 등). "자료에 없어요"로 답함
]
Region = Literal[
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기",
    "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
]  # fmt: skip
SOURCE: Final = "질병관리청 2024 지역사회건강조사"
NOT_IN_DATA_TEXT: Final = (
    "그 통계는 제가 가진 자료에 없어요. {latest}년까지의 지역사회건강조사 지표 {count}개만 알려 드릴 수 있어요: {names}. "
    "음식별 나트륨이나 하루 기준치는 물어봐 주세요."
)


def _years(values: dict[str, float | None]) -> list[str]:
    return [year for year, value in values.items() if value is not None]


class NationalStatsArgs(ToolArgs):
    indicator: Indicator
    year: int | None = None  # 비우면 가장 최근 해
    region: Region | None = None  # 비우면 전국 (시군구 중앙값)


class NationalStatsTool:
    name: ClassVar[str] = "national_stats"
    description: ClassVar[str] = (
        "질병관리청 지역사회건강조사(2015~2024년)의 전국, 시도 건강통계(성인 %)를 돌려줘요. 내 기록은 읽지 않아요. "
        "예 : '한국 성인 흡연율은?', '우울감 경험률 몇 %야?', '서울 비만율은?', '2020년 고위험음주율은?' "
        "'나 우울해', '스트레스 받아'처럼 기분을 말하는 문장에는 고르지 않아요. "
        "내 흡연, 음주를 전국과 비교해 달라면 survey_answers와 같이 골라요(예 : 흡연이면 SMOKING과 current_smoking). "
        "indicator : current_smoking 현재흡연율 / tobacco_product_use 담배제품(전자담배 포함) 현재사용률 / "
        "monthly_drinking 월간음주율 / high_risk_drinking 고위험음주율 / moderate_physical_activity 중강도 이상 "
        "신체활동 실천율 / walking 걷기 실천율 / healthy_lifestyle 건강생활실천율(금연, 절주, 걷기 모두) / "
        "obesity 비만율 / weight_control_attempt 체중조절 시도율 / breakfast 아침식사 실천율 / "
        "nutrition_label_use 영양표시 활용률 / stress 스트레스 인지율 / depression 우울감 경험률 / "
        "self_rated_health 주관적 건강인지율 / bp_awareness 혈압수치 인지율 / glucose_awareness 혈당수치 인지율 / "
        "unknown 그 밖의 통계(고혈압, 당뇨 유병률, 진단율, 나트륨, 당류 섭취량 같은 영양 섭취 통계 등). "
        "year : 물은 해(없으면 비워요, 최근 해). region : 시도 이름(서울, 경기, 제주 등, 전국이면 비워요). "
        "돌려주는 값 : name 지표 이름, year, value(%), basis(전국 시군구 중앙값인지 시도 평균값인지), change_text 전년과 비교, "
        "note 지표 설명. basis를 같이 말하고 facts에 없는 해, 숫자, 원인 풀이는 말하지 않아요"
    )
    args_model: ClassVar[type[ToolArgs]] = NationalStatsArgs
    forbidden_phrases: ClassVar[tuple[str, ...]] = ()

    async def run(self, ctx: ToolContext, args: NationalStatsArgs) -> ToolResult:
        # ctx는 쓰지 않음: 개인 기록과 상관없는 공개 통계만 돌려줌
        if args.indicator == "unknown":
            return ToolResult(self.name, "no_data", reason="NOT_IN_CATALOG")
        indicator = INDICATORS[args.indicator]
        if args.region is None:
            values, basis, page = indicator["national_median"], DATA["national_basis"], indicator["national_page"]
            where = "전국"
        else:
            values, page = indicator["by_region"][args.region], indicator["region_page"]
            basis = f"{args.region} {DATA['region_basis']}"  # "17개 시도 평균값"이라 하면 LLM이 17개 시도와 비교한 값으로 말함
            where = args.region
        years = _years(values)
        year = str(args.year) if args.year is not None else years[-1]
        if year not in years:  # 조사 범위 밖이거나 그 해 결과가 없는 지표 (예 : 2018 신체활동)
            missing = {"name": indicator["name"], "years": f"{years[0]}~{years[-1]}", "note": indicator.get("note")}
            return ToolResult(self.name, "no_data", missing, reason="NOT_IN_CATALOG")
        value = values[year]
        facts: dict[str, Any] = {
            "name": indicator["name"],
            "region": where,
            "year": int(year),
            "value": value,
            "unit": DATA["unit"],
            "basis": basis,
        }
        previous = values.get(str(int(year) - 1))
        if previous is not None:
            facts["change_text"] = _change_text(int(year) - 1, previous, value)
        if indicator.get("note"):
            facts["note"] = indicator["note"]
        # 출처는 서버가 답 끝에 그대로 붙임 (LLM이 빼먹지 않게, 숫자 대조 밖)
        facts["not_counted"] = [f"출처 : {SOURCE}, {basis} (2024 지역건강통계 한눈에 보기 {page}쪽)"]
        return ToolResult(self.name, "ok", facts)

    def fallback_text(self, result: ToolResult) -> str:
        facts = result.facts
        if result.status == "no_data":
            if facts.get("years"):
                return f"{facts['name']}은 {facts['years']}년 자료 중에 그 해 값이 없어요. {facts.get('note') or ''}".strip()
            names = ", ".join(item["name"] for item in INDICATORS.values())
            latest = _years(next(iter(INDICATORS.values()))["national_median"])[-1]
            return NOT_IN_DATA_TEXT.format(latest=latest, count=len(INDICATORS), names=names)
        text = f"{facts['year']}년 {facts['region']} {facts['name']}은 {facts['value']}%예요 ({facts['basis']})."
        return f"{text} {facts['change_text']}." if facts.get("change_text") else text


def _change_text(previous_year: int, previous: float, value: float) -> str:
    """전년과 비교 문장. 차이를 서버가 계산해 넘김 (LLM이 뺄셈한 숫자는 숫자 대조에 막힘)."""
    diff = round(value - previous, 1)
    if diff == 0:
        return f"{previous_year}년 {previous}%와 같아요"
    return f"{previous_year}년 {previous}%보다 {abs(diff)}%p {'높아요' if diff > 0 else '낮아요'}"


TOOLS[NationalStatsTool.name] = NationalStatsTool()
