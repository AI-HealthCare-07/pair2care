"""챌린지 Tool (이지희). 내가 참여 중인 챌린지들의 이번 주나 지난주 체크 합계, 목표, 달성률을 돌려줌.

숫자와 판정은 app/services/challenge_chat_rules.py가 7-3 대시보드와 같은 함수로 만들고, 여기서는 읽어서 감싸기만 함.
넘기는 것 = 기간, 실제 체크 수, 목표 안에서 센 수, 현재 목표 합, 달성률(정수 %), 남은 횟수(이번 주), 판정 코드,
            여러 챌린지인지, 현재 목표 기준 표시(지난주), 지난주 합계에서 뺀 챌린지 문장(not_counted)
안 넘기는 것 = 챌린지 제목(직접 쓴 글), 카테고리, 챌린지별 값, 날짜, 참여 시각, 짝꿍 정보, 메모
"""

from typing import ClassVar, Literal

from ai_worker.chatbot.tool_base import TOOLS, ToolArgs, ToolContext, ToolResult
from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenge_chat_rules import (
    ChallengeNoDataReason,
    challenge_progress_fallback,
    last_week_targets,
    no_challenge_facts,
    progress_facts,
    week_start_of,
)
from app.services.challenges import times_per_week_of
from app.services.prediction.display_text import INDEX_NAME


class ChallengeProgressArgs(ToolArgs):
    # 기간만 고름. 사용자는 ctx에서 받음 (IN-4). 챌린지 하나를 고르는 인자는 1차에 없음 (합계만)
    period: Literal["this_week", "last_week"] = "this_week"


class ChallengeProgressTool:
    name: ClassVar[str] = "challenge_progress"
    description: ClassVar[str] = (
        "내가 참여 중인 챌린지들의 이번 주나 지난주 체크 횟수, 목표 합계, 달성률, 남은 횟수를 합계로 돌려줘요. "
        "예 : '이번 주 챌린지 얼마나 했어?', '목표 채우려면 몇 번 더 해야 돼?' "
        f"건강 기록은 record_review, {INDEX_NAME}(위험도)나 건강 나이는 risk_explain, 오늘 추천은 daily_action으로 가요. "
        "챌린지별 횟수와 짝꿍 기록은 없어서 합계로만 말해요. "
        "checked_count : 실제 체크 수, counted_checks : 목표 안에서 센 수(목표를 넘긴 체크는 다른 챌린지에 안 더함), "
        "target_basis CURRENT_TARGET : 지난주 체크를 지금 목표로 센 값이라 '지금 목표 기준'이라고 꼭 말함, "
        "result : ACHIEVED 달성, IN_PROGRESS 진행 중, MET_BY_CURRENT_TARGET 지금 목표로는 채움, "
        "NOT_MET_BY_CURRENT_TARGET 지금 목표로는 못 채움. "
        "not_counted : 지난주 합계에서 뺀 챌린지 문장이라 답에 그대로 같이 써요"
    )
    args_model: ClassVar[type[ToolArgs]] = ChallengeProgressArgs
    forbidden_phrases: ClassVar[tuple[str, ...]] = ()  # 공통 1층, 2층만. "당시 목표"는 정상 안내에도 써서 안 막음

    async def run(self, ctx: ToolContext, args: ChallengeProgressArgs) -> ToolResult:
        repository = ChallengeRepository()
        joined = await repository.list_active_joined(ctx.user_id)
        not_counted: list[str] = []
        reason: ChallengeNoDataReason
        if joined and args.period == "last_week":
            joined, not_counted = last_week_targets(joined, ctx.today)
            reason = "NO_CHALLENGE_IN_PERIOD"
        else:
            reason = "NO_CHALLENGE"
        if not joined:
            result = no_challenge_facts(args.period, reason)
            return ToolResult(self.name, result.status, result.facts, result.reason)

        week_start = week_start_of(ctx.today, args.period)
        dates = await repository.checked_dates_by_challenge(
            ctx.user_id, [challenge.id for challenge, _ in joined], week_start
        )
        goals = [
            (times_per_week_of(membership, challenge), dates.get(challenge.id, [])) for challenge, membership in joined
        ]
        result = progress_facts(goals, week_start, args.period, not_counted)
        return ToolResult(self.name, result.status, result.facts, result.reason)

    def fallback_text(self, result: ToolResult) -> str:
        return challenge_progress_fallback(result)


TOOLS[ChallengeProgressTool.name] = ChallengeProgressTool()
