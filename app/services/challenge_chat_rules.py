"""챌린지 챗봇 Tool(challenge_progress)이 LLM에 넘길 facts 규칙. DB, LLM 없이 쓰는 순수 함수.

숫자는 7-3 대시보드 challenge와 같은 함수(week_progress, summarize_challenges)로 만들어 화면과 같은 값을 말함.
- 대상: 지금 ACTIVE이고 내가 JOINED인 챌린지, 목표는 현재 목표 (지난주도 현재 목표 기준, 당시 목표가 아님)
- 지난주: 이번 주 월요일 00:00 KST 전에 참여한 챌린지만. 참여 시각을 모르면(null) 빼되 참여 시점을 단정하지 않음
- 목표를 넘긴 체크는 다른 챌린지 부족분을 채우지 않음. 챌린지별 값, 제목, 짝꿍 정보는 넘기지 않음
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Final, Literal, Protocol

from app.services.challenge_progress import week_progress
from app.services.dashboard_rules import monday_of, summarize_challenges
from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import as_kst

PeriodArg = Literal["this_week", "last_week"]
# 챌린지 Tool이 쓰는 no_data 이유. 공통 틀 NoDataReason(ai_worker/chatbot/tool_base.py)의 일부라 그대로 넘김
ChallengeNoDataReason = Literal["NO_CHALLENGE", "NO_CHALLENGE_IN_PERIOD"]
NO_DATA_REASONS: Final[tuple[ChallengeNoDataReason, ...]] = ("NO_CHALLENGE", "NO_CHALLENGE_IN_PERIOD")

# 지난주 합계에서 뺀 챌린지 안내. 공통 틀이 답에 없으면 끝에 붙임 (#331 not_counted). 숫자를 넣지 않음
NOT_COUNTED_JOINED_AFTER: Final = "지난주가 끝난 뒤 참여한 챌린지는 지난주 합계에 넣지 않았어요."
NOT_COUNTED_JOINED_UNKNOWN: Final = "참여 시점을 확인할 수 없는 챌린지는 지난주 합계에 넣지 않았어요."

# 기본 문장 (LLM 없이 공통 틀이 바로 보냄, #319 7절)
NO_DATA_TEXTS: Final[dict[tuple[str, str], str]] = {  # (기간, reason) → 문장
    ("this_week", "NO_CHALLENGE"): "지금 참여 중인 챌린지가 없어요. 챌린지 탭에서 새로 시작해 볼 수 있어요.",
    ("last_week", "NO_CHALLENGE"): (
        "지금 참여 중인 챌린지가 없어서 지난주 기록을 여기서 셀 수 없어요. "
        "이미 끝냈거나 나간 챌린지의 기록은 여기서 세지 않아요."
    ),
    ("last_week", "NO_CHALLENGE_IN_PERIOD"): (
        "지금 참여 중인 챌린지 중에는 지난주 합계에 넣을 수 있는 챌린지가 없어요. "
        "지난주가 끝난 뒤 참여했거나 참여 시점을 확인할 수 없는 챌린지, 이미 끝냈거나 나간 챌린지는 여기서 세지 않아요."
    ),
}
LAST_WEEK_NOTE: Final = "지난주 당시 목표와는 다를 수 있어요."


class JoinedMembership(Protocol):
    """지난주 대상을 고를 때 보는 참여 행 (ChallengeParticipant)."""

    @property
    def joined_at(self) -> datetime | None: ...


@dataclass(frozen=True)
class ChallengeChatFacts:
    """Tool 결과의 알맹이. Tool이 공통 틀 ToolResult로 그대로 옮겨 담음."""

    status: Literal["ok", "no_data"]
    facts: dict[str, Any] = field(default_factory=dict)
    reason: ChallengeNoDataReason | None = None


class FactsResult(Protocol):
    """기본 문장이 읽는 결과 모양. ChallengeChatFacts와 공통 틀 ToolResult가 둘 다 맞음 (읽기만)."""

    @property
    def status(self) -> str: ...

    @property
    def facts(self) -> dict[str, Any]: ...

    @property
    def reason(self) -> str | None: ...


def week_start_of(today: date, period: PeriodArg) -> date:
    """이번 주나 지난주 월요일 (today는 KST 날짜)."""
    return monday_of(today) - timedelta(days=7 if period == "last_week" else 0)


def last_week_targets[ChallengeT, MembershipT: JoinedMembership](
    joined: Sequence[tuple[ChallengeT, MembershipT]], today: date
) -> tuple[list[tuple[ChallengeT, MembershipT]], list[str]]:
    """지난주 집계 대상과 뺀 이유 문장. 이번 주 월요일 00:00 KST 전에 참여한 것만 셈.

    시간대가 없는 값(DB에서 읽은 값)은 KST로 보고, 있는 값은 같은 시각이면 같게 비교됨 (as_kst).
    null은 언제 참여했는지 모르므로 "끝난 뒤 참여"라고 하지 않고 따로 안내.
    """
    boundary = datetime.combine(monday_of(today), time.min, tzinfo=KST)
    targets: list[tuple[ChallengeT, MembershipT]] = []
    is_joined_after = is_joined_unknown = False
    for row in joined:
        joined_at = row[1].joined_at
        if joined_at is None:
            is_joined_unknown = True
        elif as_kst(joined_at) < boundary:
            targets.append(row)
        else:
            is_joined_after = True
    not_counted = []
    if is_joined_after:
        not_counted.append(NOT_COUNTED_JOINED_AFTER)
    if is_joined_unknown:
        not_counted.append(NOT_COUNTED_JOINED_UNKNOWN)
    return targets, not_counted


def progress_facts(
    goals: Sequence[tuple[int, Sequence[date]]],
    week_start: date,
    period: PeriodArg,
    not_counted: Sequence[str] = (),
) -> ChallengeChatFacts:
    """(현재 목표, 체크 날짜) 목록 → 합계 facts. 대상이 비어 있으면 Tool이 먼저 no_data로 가야 함."""
    summary = summarize_challenges(goals, week_start)
    if summary is None:
        raise ValueError("챌린지 대상이 비어 있으면 no_challenge_facts를 써야 해요.")
    checked = sum(week_progress(dates, week_start, target)[0] for target, dates in goals)
    counted, target = summary["achieved_checks"], summary["target_checks"]
    is_done = counted >= target  # %는 0.5를 올려서 199/200도 100%가 되므로 판정은 횟수로
    facts: dict[str, Any] = {"period": period}
    if period == "last_week":
        facts["target_basis"] = "CURRENT_TARGET"
    facts |= {
        "checked_count": checked,
        "counted_checks": counted,
        "target_checks": target,
        # rate_two_decimals는 늘 정수 % ÷ 100이라 × 100 반올림이 화면 %와 같음
        "achievement_percent": round(summary["achievement_rate"] * 100),
    }
    if period == "this_week":
        facts["remaining_checks"] = target - counted
        facts["result"] = "ACHIEVED" if is_done else "IN_PROGRESS"
    else:
        facts["result"] = "MET_BY_CURRENT_TARGET" if is_done else "NOT_MET_BY_CURRENT_TARGET"
    facts["has_multiple_challenges"] = len(goals) > 1
    if period == "last_week" and not_counted:
        facts["not_counted"] = list(not_counted)
    return ChallengeChatFacts(status="ok", facts=facts)


def no_challenge_facts(period: PeriodArg, reason: ChallengeNoDataReason) -> ChallengeChatFacts:
    """no_data. facts에는 기본 문장 고르기용 기간만 (LLM에 안 넘어감)."""
    return ChallengeChatFacts(status="no_data", facts={"period": period}, reason=reason)


def challenge_progress_fallback(result: FactsResult) -> str:
    """challenge_progress 기본 문장. no_data면 기간·reason별, ok면 facts 숫자만으로 만듦.

    지난주 합계에서 뺀 챌린지 문장(not_counted)은 넣지 않음: 공통 틀이 fallback 답에도 붙여서 넣으면 두 번 나감 (#331)
    """
    facts = result.facts
    if result.status == "no_data":
        # 지난주 대상 없음은 지난주에만 생김. 혹시 이번 주로 오면 참여 챌린지 없음 문장으로 답함
        fallback = NO_DATA_TEXTS[("this_week", "NO_CHALLENGE")]
        return NO_DATA_TEXTS.get((facts["period"], str(result.reason)), fallback)
    checked, counted = facts["checked_count"], facts["counted_checks"]
    target, percent = facts["target_checks"], facts["achievement_percent"]
    if facts["period"] == "this_week":
        goal = (
            f"참여 중인 챌린지들의 목표를 합한 {target}번" if facts["has_multiple_challenges"] else f"목표 {target}번"
        )
        if checked == 0:
            total = goal if facts["has_multiple_challenges"] else f"목표는 {target}번"
            return f"이번 주는 아직 챌린지를 체크하지 않았어요. {total}이에요."
        if facts["result"] == "ACHIEVED":
            return f"이번 주 챌린지를 {checked}번 체크해서 {goal}을 모두 채웠어요."
        return (
            f"이번 주 챌린지를 {checked}번 체크했어요. {goal} 중 {counted}번을 채워 달성률은 {percent}%이고, "
            f"목표까지 {facts['remaining_checks']}번 남았어요."
        )
    goal = (
        f"참여 중인 챌린지들의 현재 목표를 합한 {target}번"
        if facts["has_multiple_challenges"]
        else f"현재 목표 {target}번"
    )
    if checked == 0:
        body = f"지난주에는 지금 참여 중인 챌린지의 체크가 없었어요({goal})."
    elif facts["result"] == "MET_BY_CURRENT_TARGET":
        body = f"지난주에는 챌린지를 {checked}번 체크해서 {goal}을 모두 채웠어요."
    else:
        body = f"지난주에는 챌린지를 {checked}번 체크했고 {goal} 중 {counted}번을 채웠어요(달성률 {percent}%)."
    return f"지금 목표 기준으로 보면, {body} {LAST_WEEK_NOTE}"
