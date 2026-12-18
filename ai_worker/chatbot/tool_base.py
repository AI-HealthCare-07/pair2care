"""챗봇 Tool 공통 모양 (docs/chatbot-tool-contract.md 3절, #318).

Tool 담당은 run, fallback_text, 인자 모델만 만듦. 위기 표현, 의도 분류, LLM 호출, 숫자 대조, 보류 기록은 공통 틀이 함.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, ClassVar, Literal, Protocol

from pydantic import BaseModel, ConfigDict

NoDataReason = Literal[
    "NO_RECORD",  # 그 기간에 기록이 없음
    "NOT_IN_CATALOG",  # 식단 : foods에 없는 음식. 전국 통계 : 자료에 없는 지표, 연도
    "RECOMMENDATION_HELD",  # 오늘의 한 가지 : 가드레일로 추천 보류
    "NO_SURVEY",  # 위험도, 설문 답 : 설문 없음 (5-2 404)
    "MANAGED_DISEASE",  # 위험도 : 이미 진단받은 질환
    "PREGNANT",  # 위험도 : 임신 중
    "AGE_OUT_OF_RANGE",  # 위험도 : 30~69세 밖
    "PREDICTION_MISSING",  # 위험도 : 예측 행이 없음 (예측 실패, 화면 "다시 계산" 카드)
    "FOOD_NOT_SELECTED",  # 식단 : 사진은 올렸는데 음식을 아직 안 고른 끼니 (분석 실패 포함)
    "MEAL_ANALYZING",  # 식단 : 사진을 분석하고 있는 끼니
    "NO_CHALLENGE",  # 챌린지 : 참여 중인 챌린지가 없음
    "NO_CHALLENGE_IN_PERIOD",  # 챌린지 : 참여 중인 챌린지는 있지만 지난주 집계 대상이 없음
    "SERVER_ONLY",  # 설문 답 : 진단, 임신 여부만 물음. 답은 있지만 LLM 없이 서버 문장으로 (공통 금지어 "진단")
]


@dataclass(frozen=True)
class ToolContext:
    """서버가 채움. LLM에 안 보이고 못 바꿈 (IN-4)."""

    user_id: int
    today: date  # KST
    now: datetime  # KST


class ToolArgs(BaseModel):
    """LLM이 채우는 인자의 부모. 허용 목록 밖 값, 모르는 키는 거절."""

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class ToolResult:
    tool: str  # Tool.name과 같게
    status: Literal["ok", "no_data"]  # no_data면 LLM 안 부르고 공통 틀이 fallback_text로 답함
    facts: dict[str, Any] = field(default_factory=dict)  # LLM에 넘길 값 (계약 문서 4절)
    reason: NoDataReason | None = None  # no_data일 때 필수


class Tool(Protocol):
    name: ClassVar[str]  # 영문 snake_case
    description: ClassVar[str]  # LLM이 Tool 고를 때 보는 유일한 설명 (계약 문서 3-1)
    args_model: ClassVar[type[ToolArgs]]
    forbidden_phrases: ClassVar[tuple[str, ...]]  # 이 Tool 답에만 추가로 막을 말

    async def run(
        self, ctx: ToolContext, args: Any
    ) -> ToolResult: ...  # 각 Tool은 자기 args_model로 받음 (Protocol에 ToolArgs로 두면 mypy가 막음)

    def fallback_text(self, result: ToolResult) -> str: ...


TOOLS: dict[
    str, Tool
] = {}  # 공통 틀이 이름으로 찾음. 각 Tool 파일에서 등록, ai_worker/chatbot/tools/__init__.py에서 불러옴
