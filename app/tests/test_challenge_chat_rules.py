"""챌린지 챗봇 Tool(challenge_progress) facts 규칙. DB, LLM 없이 순수 함수만 봄.

집계는 7-3 대시보드 함수(week_progress, summarize_challenges)를 그대로 써서 화면과 같은 값. 지난주는 현재 목표 기준.
"""

import re
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from app.services.challenge_chat_rules import (
    NO_DATA_REASONS,
    NOT_COUNTED_JOINED_AFTER,
    NOT_COUNTED_JOINED_UNKNOWN,
    ChallengeChatFacts,
    ChallengeNoDataReason,
    PeriodArg,
    challenge_progress_fallback,
    last_week_targets,
    no_challenge_facts,
    progress_facts,
    week_start_of,
)
from app.services.health_log_rules import KST

TODAY = date(2026, 12, 9)  # 수요일
THIS_MONDAY = date(2026, 12, 7)
LAST_MONDAY = date(2026, 11, 30)
THIS_WEEK_KEYS = {
    "period",
    "checked_count",
    "counted_checks",
    "target_checks",
    "achievement_percent",
    "remaining_checks",
    "result",
    "has_multiple_challenges",
}
LAST_WEEK_KEYS = THIS_WEEK_KEYS - {"remaining_checks"} | {"target_basis"}


def days(*items: tuple[int, int]) -> list[date]:
    return [date(2026, month, day) for month, day in items]


def joined(joined_at: datetime | None) -> tuple[str, SimpleNamespace]:
    # (챌린지 자리, 참여 행) 짝. 규칙 함수는 참여 행의 joined_at만 봄
    return ("챌린지", SimpleNamespace(joined_at=joined_at))


def this_week(*goals: tuple[int, list[date]]) -> dict[str, Any]:
    return progress_facts(list(goals), THIS_MONDAY, "this_week").facts


def last_week(*goals: tuple[int, list[date]], not_counted: list[str] | None = None) -> dict[str, Any]:
    return progress_facts(list(goals), LAST_MONDAY, "last_week", not_counted or []).facts


# C1 이번 주 facts


def test_this_week_sums_without_moving_overflow_to_other_challenge() -> None:
    # CH-03: 걷기 목표 2·체크 3번, 물 목표 4·체크 2번 → 넘긴 1번이 물 부족분을 메우지 않음 (남은 횟수 1이 아니라 2)
    walk = (2, days((12, 7), (12, 8), (12, 9)))
    water = (4, days((12, 7), (12, 9)))

    result = progress_facts([walk, water], THIS_MONDAY, "this_week")

    assert result == ChallengeChatFacts(
        status="ok",
        facts={
            "period": "this_week",
            "checked_count": 5,
            "counted_checks": 4,
            "target_checks": 6,
            "achievement_percent": 67,
            "remaining_checks": 2,
            "result": "IN_PROGRESS",
            "has_multiple_challenges": True,
        },
    )


def test_this_week_zero_checks_is_ok_not_no_data() -> None:
    facts = this_week((3, []))

    assert facts["checked_count"] == 0 and facts["counted_checks"] == 0 and facts["achievement_percent"] == 0
    assert facts["remaining_checks"] == 3 and facts["result"] == "IN_PROGRESS"
    assert facts["has_multiple_challenges"] is False


def test_this_week_achieved_keeps_real_checks() -> None:
    # CH-16: 목표 2, 체크 3번 → 실제 체크는 3, 목표 안에서 센 수는 2, 100% (150% 아님)
    facts = this_week((2, days((12, 7), (12, 8), (12, 9))))

    assert (facts["checked_count"], facts["counted_checks"], facts["target_checks"]) == (3, 2, 2)
    assert facts["achievement_percent"] == 100 and facts["remaining_checks"] == 0
    assert facts["result"] == "ACHIEVED"


def test_result_uses_remaining_not_rounded_percent() -> None:
    # 199/200 = 99.5% → 화면 반올림으로 100%지만 1번 남았으니 달성이 아님
    facts = this_week(*[(1, days((12, 7)))] * 199, (1, []))

    assert facts["achievement_percent"] == 100 and facts["remaining_checks"] == 1
    assert facts["result"] == "IN_PROGRESS"


def test_checks_outside_week_are_ignored() -> None:
    # 지난주 일요일(12/6)과 다음 주 월요일(12/14)은 이번 주가 아님
    facts = this_week((7, days((12, 6), (12, 7), (12, 13), (12, 14))))

    assert facts["checked_count"] == 2


# C2 달성률


@pytest.mark.parametrize(
    ("target", "checks", "percent"),
    [(3, 2, 67), (6, 1, 17), (3, 0, 0), (2, 3, 100), (7, 2, 29), (3, 1, 33), (4, 1, 25)],
)
def test_percent_is_dashboard_rate_as_integer(target: int, checks: int, percent: int) -> None:
    checked = days(*[(12, 7 + index) for index in range(checks)])

    assert this_week((target, checked))["achievement_percent"] == percent


def test_percent_round_trips_every_integer() -> None:
    # rate_two_decimals는 정수 % ÷ 100 → ×100 반올림이 늘 원래 정수 (0.58 × 100 = 57.999…도 58)
    for counted in range(101):
        goals = [(1, days((12, 7)))] * counted + [(1, [])] * (100 - counted)
        assert this_week(*goals)["achievement_percent"] == counted


# C3 지난주 facts


def test_last_week_uses_current_target_basis_without_remaining() -> None:
    # CH-08: 지금 목표 4, 지난주 체크 2번 → 지금 목표 기준 50%, 남은 횟수는 넣지 않음
    result = progress_facts([(4, days((12, 2), (12, 4)))], LAST_MONDAY, "last_week", [])

    assert result.facts == {
        "period": "last_week",
        "target_basis": "CURRENT_TARGET",
        "checked_count": 2,
        "counted_checks": 2,
        "target_checks": 4,
        "achievement_percent": 50,
        "result": "NOT_MET_BY_CURRENT_TARGET",
        "has_multiple_challenges": False,
    }


def test_last_week_met_by_current_target() -> None:
    facts = last_week((3, days((12, 1), (12, 3), (12, 5))))

    assert facts["result"] == "MET_BY_CURRENT_TARGET" and facts["achievement_percent"] == 100


def test_last_week_counts_only_last_week_dates() -> None:
    # CH-14: 목표 7, 체크 11/29·11/30·12/6·12/7 → 지난주는 11/30, 12/6만
    facts = last_week((7, days((11, 29), (11, 30), (12, 6), (12, 7))))

    assert (facts["checked_count"], facts["target_checks"], facts["achievement_percent"]) == (2, 7, 29)


def test_last_week_not_counted_only_when_given() -> None:
    plain = last_week((3, []))
    with_note = last_week((3, []), not_counted=[NOT_COUNTED_JOINED_AFTER])

    assert "not_counted" not in plain
    assert with_note["not_counted"] == [NOT_COUNTED_JOINED_AFTER]


def test_last_week_multiple_is_counted_after_exclusion() -> None:
    # CH-12: 참여 2개 중 하나(12/8 참여)를 빼면 대상은 1개 → 여러 개가 아님
    walk = ((3, days((12, 1), (12, 2))), SimpleNamespace(joined_at=datetime(2026, 11, 20, 9, tzinfo=KST)))
    water = ((3, days((12, 8))), SimpleNamespace(joined_at=datetime(2026, 12, 8, 9, tzinfo=KST)))
    targets, not_counted = last_week_targets([walk, water], TODAY)
    facts = last_week(*[goal for goal, _ in targets], not_counted=not_counted)

    assert targets == [walk]
    assert facts["has_multiple_challenges"] is False
    assert (facts["checked_count"], facts["target_checks"], facts["achievement_percent"]) == (2, 3, 67)


# C4 허용 키, 숫자 없는 문자열


def test_facts_keys_are_exactly_allow_list() -> None:
    assert set(this_week((3, []), (2, []))) == THIS_WEEK_KEYS
    assert set(last_week((3, []))) == LAST_WEEK_KEYS
    assert set(last_week((3, []), not_counted=[NOT_COUNTED_JOINED_UNKNOWN])) == LAST_WEEK_KEYS | {"not_counted"}


def test_string_facts_have_no_digits() -> None:
    # 숫자 대조(OUT-2)는 facts 문자열 속 숫자도 모음 → 문장과 코드에 숫자가 있으면 허용 목록이 넓어짐
    facts = last_week((3, []), not_counted=[NOT_COUNTED_JOINED_AFTER, NOT_COUNTED_JOINED_UNKNOWN])
    texts = [value for value in facts.values() if isinstance(value, str)] + facts["not_counted"]
    texts += [value for value in this_week((3, []), (2, days((12, 7)))).values() if isinstance(value, str)]

    assert texts and not any(re.search(r"\d", text) for text in texts)


def test_progress_facts_needs_at_least_one_challenge() -> None:
    # 대상이 없으면 Tool이 먼저 no_data로 감. 빈 목록으로 부르면 잘못 쓴 것이라 바로 알림
    with pytest.raises(ValueError):
        progress_facts([], THIS_MONDAY, "this_week")


# C5 주 시작일


@pytest.mark.parametrize(
    ("today", "this_monday"),
    [
        (date(2026, 12, 7), date(2026, 12, 7)),
        (date(2026, 12, 9), date(2026, 12, 7)),
        (date(2026, 12, 13), date(2026, 12, 7)),
    ],
)
def test_week_start_of_period(today: date, this_monday: date) -> None:
    assert week_start_of(today, "this_week") == this_monday
    assert week_start_of(today, "last_week") == date(2026, 11, 30)


# C6 지난주 대상


def test_last_week_targets_kst_boundary() -> None:
    # CH-09: 12/6 23:59:59 KST 참여는 지난주 대상, 12/7 00:00:00 KST 참여는 지난주가 끝난 뒤
    before = joined(datetime(2026, 12, 6, 23, 59, 59, tzinfo=KST))
    at_monday = joined(datetime(2026, 12, 7, 0, 0, 0, tzinfo=KST))

    targets, not_counted = last_week_targets([before, at_monday], TODAY)

    assert targets == [before]
    assert not_counted == [NOT_COUNTED_JOINED_AFTER]


def test_last_week_targets_same_instant_in_utc() -> None:
    # 12/6 14:59:59 UTC = 12/6 23:59:59 KST (포함), 12/6 15:00:00 UTC = 12/7 00:00 KST (제외)
    before = joined(datetime(2026, 12, 6, 14, 59, 59, tzinfo=UTC))
    at_monday = joined(datetime(2026, 12, 6, 15, 0, 0, tzinfo=UTC))

    targets, not_counted = last_week_targets([before, at_monday], TODAY)

    assert targets == [before] and not_counted == [NOT_COUNTED_JOINED_AFTER]


def test_last_week_targets_reads_naive_time_as_kst() -> None:
    # DB(timezone=Asia/Seoul)에서 시간대 없이 읽힌 값은 KST로 봄 (as_kst, 식단과 같음). 비교에서 TypeError가 나면 안 됨
    before = joined(datetime(2026, 12, 6, 23, 59, 59))
    at_monday = joined(datetime(2026, 12, 7, 0, 0, 0))

    targets, not_counted = last_week_targets([before, at_monday], TODAY)

    assert targets == [before] and not_counted == [NOT_COUNTED_JOINED_AFTER]


def test_last_week_targets_null_joined_at_has_own_sentence() -> None:
    # 참여 시각을 모르면 빼되 "지난주가 끝난 뒤 참여"라고 하지 않음
    unknown = joined(None)
    old = joined(datetime(2026, 11, 20, 9, tzinfo=KST))

    targets, not_counted = last_week_targets([unknown, old], TODAY)

    assert targets == [old]
    assert not_counted == [NOT_COUNTED_JOINED_UNKNOWN]


def test_last_week_targets_sentences_once_each_in_fixed_order() -> None:
    rows = [
        joined(None),
        joined(datetime(2026, 12, 8, tzinfo=KST)),
        joined(None),
        joined(datetime(2026, 12, 9, tzinfo=KST)),
    ]

    targets, not_counted = last_week_targets(rows, TODAY)

    assert targets == []
    assert not_counted == [NOT_COUNTED_JOINED_AFTER, NOT_COUNTED_JOINED_UNKNOWN]


def test_not_counted_sentences_do_not_say_start_date() -> None:
    # 참여일과 시작일을 섞지 않음, 참여 시각 모름을 "끝난 뒤 참여"로 단정하지 않음
    assert "시작" not in NOT_COUNTED_JOINED_AFTER + NOT_COUNTED_JOINED_UNKNOWN
    assert "끝난 뒤" not in NOT_COUNTED_JOINED_UNKNOWN


# C7 no_data


@pytest.mark.parametrize("reason", NO_DATA_REASONS)
def test_no_data_facts_only_period(reason: ChallengeNoDataReason) -> None:
    result = no_challenge_facts("last_week", reason)

    assert result == ChallengeChatFacts(status="no_data", facts={"period": "last_week"}, reason=reason)


# C8 fallback_text


def fallback(facts: dict[str, Any]) -> str:
    return challenge_progress_fallback(ChallengeChatFacts(status="ok", facts=facts))


def test_fallback_this_week_in_progress() -> None:
    assert fallback(this_week((3, days((12, 7), (12, 8))))) == (
        "이번 주 챌린지를 2번 체크했어요. 목표 3번 중 2번을 채워 달성률은 67%이고, 목표까지 1번 남았어요."
    )


def test_fallback_this_week_multiple_says_summed_target() -> None:
    assert fallback(this_week((2, days((12, 7), (12, 8), (12, 9))), (4, days((12, 7), (12, 9))))) == (
        "이번 주 챌린지를 5번 체크했어요. 참여 중인 챌린지들의 목표를 합한 6번 중 4번을 채워 달성률은 67%이고, "
        "목표까지 2번 남았어요."
    )


def test_fallback_this_week_zero_and_achieved() -> None:
    assert fallback(this_week((3, []))) == "이번 주는 아직 챌린지를 체크하지 않았어요. 목표는 3번이에요."
    assert fallback(this_week((3, []), (2, []))) == (
        "이번 주는 아직 챌린지를 체크하지 않았어요. 참여 중인 챌린지들의 목표를 합한 5번이에요."
    )
    assert fallback(this_week((2, days((12, 7), (12, 8), (12, 9))))) == (
        "이번 주 챌린지를 3번 체크해서 목표 2번을 모두 채웠어요."
    )


def test_fallback_last_week_always_says_current_target() -> None:
    not_met = fallback(last_week((4, days((12, 2), (12, 4)))))
    met = fallback(last_week((3, days((12, 1), (12, 3), (12, 5)))))
    zero = fallback(last_week((3, [])))
    multiple = fallback(
        last_week(
            (
                3,
                days(
                    (12, 1),
                ),
            ),
            (2, []),
        )
    )

    assert not_met == (
        "지금 목표 기준으로 보면, 지난주에는 챌린지를 2번 체크했고 현재 목표 4번 중 2번을 채웠어요(달성률 50%). "
        "지난주 당시 목표와는 다를 수 있어요."
    )
    assert met == (
        "지금 목표 기준으로 보면, 지난주에는 챌린지를 3번 체크해서 현재 목표 3번을 모두 채웠어요. "
        "지난주 당시 목표와는 다를 수 있어요."
    )
    assert zero == (
        "지금 목표 기준으로 보면, 지난주에는 지금 참여 중인 챌린지의 체크가 없었어요(현재 목표 3번). "
        "지난주 당시 목표와는 다를 수 있어요."
    )
    assert "참여 중인 챌린지들의 현재 목표를 합한 5번 중 1번" in multiple
    assert all(text.startswith("지금 목표 기준으로 보면") for text in (not_met, met, zero, multiple))


def test_fallback_does_not_repeat_not_counted() -> None:
    # 공통 틀이 not_counted를 fallback 답에도 붙이므로 여기 넣으면 두 번 나감 (#331)
    text = fallback(last_week((3, []), not_counted=[NOT_COUNTED_JOINED_AFTER, NOT_COUNTED_JOINED_UNKNOWN]))

    assert NOT_COUNTED_JOINED_AFTER not in text and NOT_COUNTED_JOINED_UNKNOWN not in text
    assert "넣지 않았어요" not in text


def test_fallback_no_data_texts() -> None:
    def text(period: PeriodArg, reason: ChallengeNoDataReason) -> str:
        return challenge_progress_fallback(no_challenge_facts(period, reason))

    assert (
        text("this_week", "NO_CHALLENGE") == "지금 참여 중인 챌린지가 없어요. 챌린지 탭에서 새로 시작해 볼 수 있어요."
    )
    assert text("last_week", "NO_CHALLENGE") == (
        "지금 참여 중인 챌린지가 없어서 지난주 기록을 여기서 셀 수 없어요. "
        "이미 끝냈거나 나간 챌린지의 기록은 여기서 세지 않아요."
    )
    assert text("last_week", "NO_CHALLENGE_IN_PERIOD") == (
        "지금 참여 중인 챌린지 중에는 지난주 합계에 넣을 수 있는 챌린지가 없어요. "
        "지난주가 끝난 뒤 참여했거나 참여 시점을 확인할 수 없는 챌린지, 이미 끝냈거나 나간 챌린지는 여기서 세지 않아요."
    )


def test_fallback_unexpected_this_week_in_period_uses_no_challenge_text() -> None:
    # 지난주 대상 없음은 지난주에만 생김. 혹시 이번 주로 오면 지난주 문장을 쓰지 않고 참여 챌린지 없음 문장으로
    text = challenge_progress_fallback(no_challenge_facts("this_week", "NO_CHALLENGE_IN_PERIOD"))

    assert text == "지금 참여 중인 챌린지가 없어요. 챌린지 탭에서 새로 시작해 볼 수 있어요."


def test_last_week_no_data_never_says_user_did_nothing() -> None:
    # 지난주 집계 대상이 없다고 지난주에 챌린지를 안 했다고 단정하지 않음 (끝낸 챌린지를 했을 수 있음)
    for reason in NO_DATA_REASONS:
        text = challenge_progress_fallback(no_challenge_facts("last_week", reason))
        assert not any(word in text for word in ("안 했", "하지 않았", "없었어요", "이번 주에 시작"))
