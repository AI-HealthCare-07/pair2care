"""오늘의 한 가지 Tool (김지연). 기존 추천(api.md 11장)을 감싸서 돌려줌. 1차 12/11.

규칙표 내 열 : 넘기는 것 = 추천 문장, 출처 이름, 내가 남긴 피드백 (날짜는 늘 오늘이라 안 넘김)
              안 넘기는 것 = 추천을 고른 이유(위험 단계, 점수, 건강 나이, 걷기 일수 같은 facts 원값), 메모
"""

import re
from typing import ClassVar

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult
from app.models.recommendations import GenerationStatus
from app.repositories.recommendation_repository import RecommendationFeedbackRepository, RecommendationRepository
from app.services.prediction.display_text import INDEX_NAME


class DailyActionArgs(ToolArgs):
    # 1차는 오늘 추천만 봄. 사용자, 날짜는 ctx에서 받으므로 인자 없음
    pass


class DailyActionTool:
    name: ClassVar[str] = "daily_action"
    description: ClassVar[str] = (
        "이미 만들어진 오늘 추천 문장과 출처, 사용자가 남긴 피드백을 돌려줘요. 새 추천을 만들지는 않아요. "
        "예 : '오늘 뭐 하라고 했지?', '이걸 왜 하라는 거야?' "
        f"{INDEX_NAME}(위험도)나 건강 나이는 risk_explain, 지난주 기록 비교는 record_review, "
        "챌린지 달성률은 challenge_progress로 가요. "
        "feedback : is_helpful이 true면 도움 됐다고 남김, false면 도움 안 됐다고 남김, 키가 없으면 아직 안 남김"
    )
    args_model: ClassVar[type[ToolArgs]] = DailyActionArgs
    # 화면 이름(관리 지수)은 안 넣음: risk_explain과 같이 불린 답까지 막힘(#411 CodeRabbit). 이 Tool만 불린 답은 RISK_ONLY_PHRASES가 막음
    forbidden_phrases: ClassVar[tuple[str, ...]] = ("위험도", "위험 단계", "건강 나이")

    async def run(self, ctx: ToolContext, args: DailyActionArgs) -> ToolResult:
        rec = await RecommendationRepository.daily(ctx.user_id, ctx.today)
        if rec is None or rec.status != GenerationStatus.COMPLETED:
            return ToolResult(self.name, "no_data", reason="NO_RECORD")
        if not rec.sources:
            return ToolResult(self.name, "no_data", reason="RECOMMENDATION_HELD")

        feedback = await RecommendationFeedbackRepository.find(rec.id)
        facts: dict[str, object] = {
            "content": re.sub(r"\s*\[\d+\]", "", rec.content),
            "sources": [s["title"] for s in rec.sources],
        }
        if feedback is not None:
            facts["feedback"] = {"is_helpful": feedback.is_helpful, "reason": feedback.reason}
        return ToolResult(self.name, "ok", facts)

    def fallback_text(self, result: ToolResult) -> str:
        if result.reason == "NO_RECORD":
            return "오늘의 한 가지가 아직 준비 중이에요. 조금 뒤에 다시 물어봐 주세요."
        if result.reason == "RECOMMENDATION_HELD":
            return "오늘은 딱 맞는 추천을 찾지 못해서 쉬어 가요. 내일 다시 준비해 둘게요."
        return f"오늘의 한 가지는 '{result.facts['content']}'예요. 자세한 설명은 홈 화면 카드에서 볼 수 있어요."


TOOLS[DailyActionTool.name] = DailyActionTool()
