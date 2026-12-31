"""챗봇 "기록 돌아보기" Tool에 넘길 서버 계산 (12/8 건강 도우미 챗봇 가드레일 규칙표, 최현영 영역).

숫자와 판정은 서버가 정하고 LLM은 문장만 씀. 메모는 다루지 않음. DB 없이 도는 순수 함수 테스트.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal

from app.models.health_logs import HealthLog, HealthLogType
from app.services.dashboard_rules import summarize_week_logs
from app.services.health_log_rules import KST
from app.services.record_review_rules import (
    compare_weeks,
    count_severe_blood_pressure,
    is_severe_blood_pressure,
    missing_days,
    not_logged_today,
    record_review_fallback,
    review_facts,
    week_comparison,
)

WEEK_START = date(2026, 11, 23)  # 월요일


def log(log_type: HealthLogType, day: int, value: str, value2: str | None = None, hour: int = 9) -> HealthLog:
    when = datetime(2026, 11, day, hour, tzinfo=KST)
    return HealthLog(
        id=day * 100 + hour,
        user_id=1,
        log_type=log_type,
        value=Decimal(value),
        value2=Decimal(value2) if value2 else None,
        measured_at=when,
        created_at=when,
    )


# ───── 혈압 180/120 이상 (검진 SEVERE와 같은 기준, #291 화면 카드와 같은 값) ─────


def test_severe_blood_pressure_uses_checkup_severe_band() -> None:
    assert is_severe_blood_pressure(Decimal(180), Decimal(90))  # 수축기만 180
    assert is_severe_blood_pressure(Decimal(150), Decimal(120))  # 이완기만 120
    assert not is_severe_blood_pressure(Decimal(179), Decimal(119))  # 경계 바로 아래
    assert not is_severe_blood_pressure(Decimal(185), None)  # 이완기 없는 행은 세지 않음 (혈압은 둘 다 필수라 방어용)


def test_count_severe_only_blood_pressure_rows() -> None:
    rows = [
        log(HealthLogType.BLOOD_PRESSURE, 23, "182", "95"),
        log(HealthLogType.BLOOD_PRESSURE, 24, "130", "85"),
        log(HealthLogType.BLOOD_PRESSURE, 25, "140", "121", hour=21),
        log(HealthLogType.BLOOD_GLUCOSE, 25, "190"),  # 혈당 190은 혈압이 아님
    ]
    assert count_severe_blood_pressure(rows) == 2


# ───── 기록 빠진 날 (그 주 월요일 ~ 어제, 오늘과 미래 날짜는 셈하지 않음) ─────


def test_missing_days_until_yesterday_only() -> None:
    rows = [log(HealthLogType.STEPS, 23, "6000"), log(HealthLogType.STEPS, 25, "7000")]
    today = date(2026, 11, 26)  # 목요일 → 월~수만 봄. 오늘은 아직 안 끝나서 빠진 날이 아님 (12/17 운영 확인)
    assert missing_days(rows, HealthLogType.STEPS, WEEK_START, today) == [date(2026, 11, 24)]


def test_missing_days_on_monday_is_empty() -> None:
    assert missing_days([], HealthLogType.STEPS, WEEK_START, WEEK_START) == []


def test_not_logged_today_only_this_week() -> None:
    rows = [log(HealthLogType.STEPS, 26, "6000")]
    today = date(2026, 11, 26)
    assert not_logged_today(rows, ["STEPS", "WEIGHT"], WEEK_START, today) == ["WEIGHT"]
    assert not_logged_today([], ["STEPS"], WEEK_START, date(2026, 12, 1)) == []  # 지난 주차는 오늘이 주 밖


def test_missing_days_past_week_sees_whole_week_and_other_types_ignored() -> None:
    rows = [
        log(HealthLogType.BLOOD_PRESSURE, 23, "130", "85"),
        log(HealthLogType.BLOOD_PRESSURE, 23, "128", "84", hour=21),  # 하루 두 번 재도 하루로 셈
        log(HealthLogType.STEPS, 24, "5000"),  # 다른 종류는 안 셈
    ]
    today = date(2026, 12, 8)  # 지난 주차를 볼 때는 일요일까지 7일
    missing = missing_days(rows, HealthLogType.BLOOD_PRESSURE, WEEK_START, today)
    assert len(missing) == 6 and date(2026, 11, 23) not in missing and missing[-1] == date(2026, 11, 29)


def test_missing_days_future_week_is_empty() -> None:
    assert missing_days([], HealthLogType.STEPS, WEEK_START, date(2026, 11, 22)) == []


# ───── 지난주 대비 (방향만 서버가 정함, 좋다/나쁘다는 정하지 않음) ─────


def test_compare_weeks_direction_and_unsigned_difference() -> None:
    # 차이는 부호 없이, 방향은 direction으로만 (LLM이 "3 낮아졌어요"라고 써도 숫자 검사에 안 걸리게, #314 리뷰)
    this_week = summarize_week_logs(
        [log(HealthLogType.BLOOD_PRESSURE, 30, "128", "82"), log(HealthLogType.STEPS, 30, "7000")]
    )
    last_week = summarize_week_logs(
        [log(HealthLogType.BLOOD_PRESSURE, 23, "131", "82"), log(HealthLogType.STEPS, 23, "7000")]
    )

    result = compare_weeks(this_week, last_week)

    assert result["BLOOD_PRESSURE"] == {
        "systolic": {"direction": "DOWN", "difference": 3.0},
        "diastolic": {"direction": "SAME", "difference": 0.0},
    }
    assert result["STEPS"] == {"average": {"direction": "SAME", "difference": 0.0}}


def test_compare_weeks_sum_types_use_weekly_total() -> None:
    # 음주, 운동은 평균 대신 주간 합계 (적게 마셨지만 자주 마시면 평균만으로는 방향이 반대로 나옴, #314 지연 리뷰)
    this_week = summarize_week_logs(
        [log(HealthLogType.ALCOHOL, 30, "1", hour=hour) for hour in (12, 19, 22)]
    )  # 합계 3잔, 평균 1잔
    last_week = summarize_week_logs([log(HealthLogType.ALCOHOL, 23, "2")])  # 합계 2잔, 평균 2잔

    assert compare_weeks(this_week, last_week)["ALCOHOL"] == {"total": {"direction": "UP", "difference": 1.0}}


def test_compare_weeks_only_types_logged_in_both_weeks() -> None:
    this_week = summarize_week_logs([log(HealthLogType.WEIGHT, 30, "70.4")])
    last_week = summarize_week_logs([log(HealthLogType.STEPS, 23, "5000")])
    assert compare_weeks(this_week, last_week) == {}  # 한쪽에만 있으면 비교 안 함 (지어내지 않음)


def test_compare_weeks_rounds_half_up_to_one_decimal() -> None:
    this_week = summarize_week_logs([log(HealthLogType.WEIGHT, 30, "70.45")])
    last_week = summarize_week_logs([log(HealthLogType.WEIGHT, 23, "70.0")])
    assert compare_weeks(this_week, last_week)["WEIGHT"] == {"average": {"direction": "UP", "difference": 0.5}}


# ───── 챗봇 Tool facts와 기본 문장 (계약 문서 4절, #318 현영 리뷰 1~3) ─────

THIS_MONDAY = date(2026, 11, 30)
TODAY = date(2026, 12, 2)  # 수요일


def this_week_rows() -> list[HealthLog]:
    return [
        log(HealthLogType.STEPS, 30, "6000"),
        log(HealthLogType.BLOOD_PRESSURE, 30, "182", "95"),
        log(HealthLogType.BLOOD_PRESSURE, 30, "128", "82", hour=21),
        log(HealthLogType.CONDITION, 30, "2"),
    ]


def test_facts_only_selected_type() -> None:
    # "걸음 수 어땠어?"에 혈압 숫자가 섞이지 않게 (#318 리뷰 1)
    result = review_facts(this_week_rows(), [], THIS_MONDAY, TODAY, "this_week", "STEPS")

    assert result.status == "ok"
    assert set(result.facts["records"]) == {"STEPS"}
    assert "severe_bp_count" not in result.facts
    assert result.facts["records"]["STEPS"] == {"days_logged": 1, "avg": 6000.0}


def test_facts_all_types_with_severe_count_and_missing_dates_as_text() -> None:
    result = review_facts(this_week_rows(), [], THIS_MONDAY, TODAY, "this_week", None)

    facts = result.facts
    assert facts["period"] == "this_week" and facts["week"] == "11월 30일 ~ 12월 6일"
    assert facts["records"]["BLOOD_PRESSURE"] == {"count": 2, "systolic_avg": 155.0, "diastolic_avg": 88.5}
    assert facts["severe_bp_count"] == 1
    # 빠진 날은 날짜 문자열로 (#318 리뷰 3), 어제(화)까지만. 오늘(수)은 not_logged_today로 따로
    assert facts["missing_dates"]["STEPS"] == ["12월 1일"]
    assert set(facts["not_logged_today"]) == {"STEPS", "BLOOD_PRESSURE", "CONDITION"}
    # 컨디션은 0~2 평균 대신 날 수로 (#318 리뷰 2)
    assert facts["records"]["CONDITION"] == {"days_logged": 1, "good_days": 1, "normal_days": 0, "bad_days": 0}
    assert "memo" not in str(facts)


def test_facts_compare_last_week_without_condition() -> None:
    last = [log(HealthLogType.STEPS, 23, "5000"), log(HealthLogType.CONDITION, 23, "0")]
    facts = review_facts(this_week_rows(), last, THIS_MONDAY, TODAY, "this_week", None).facts

    assert facts["vs_last_week"] == {"STEPS": {"average": {"direction": "UP", "difference": 1000.0}}}


def test_facts_say_which_types_had_nothing_to_compare() -> None:
    # 월요일에 "지난주보다 혈압 좋아졌어?" : 지난주 같은 요일까지 혈압이 없으면 비교를 조용히 빼지 않고 한 문장으로 알림 (12/21 운영 확인)
    last = [log(HealthLogType.STEPS, 23, "5000"), log(HealthLogType.CONDITION, 23, "0")]
    facts = review_facts(this_week_rows(), last, THIS_MONDAY, TODAY, "this_week", None).facts

    # 걸음 수는 비교됨, 컨디션은 원래 비교 안 함. not_counted라 LLM은 안 보고 서버가 답 끝에 그대로 붙임
    assert facts["not_counted"] == ["지난주 같은 요일까지는 혈압 기록이 없어서 비교할 수 없어요."]


def test_facts_not_compared_note_for_last_week_and_absent_when_all_compared() -> None:
    rows = [log(HealthLogType.BLOOD_PRESSURE, 30, "128", "82"), log(HealthLogType.STEPS, 30, "6000")]
    last_week = review_facts(rows, [], THIS_MONDAY, TODAY, "last_week", None).facts
    assert last_week["not_counted"] == ["그 전 주는 혈압, 걸음 수 기록이 없어서 비교할 수 없어요."]

    both = [log(HealthLogType.BLOOD_PRESSURE, 23, "130", "84"), log(HealthLogType.STEPS, 23, "5000")]
    assert "not_counted" not in review_facts(rows, both, THIS_MONDAY, TODAY, "this_week", None).facts


def test_facts_glucose_alert_counts_match_record_screen() -> None:
    # 기록 화면(#349 recordTypes.ts)과 같은 기준 : 300 이상, 70 미만
    rows = [
        log(HealthLogType.BLOOD_GLUCOSE, 30, "300"),
        log(HealthLogType.BLOOD_GLUCOSE, 30, "69", hour=21),
        log(HealthLogType.BLOOD_GLUCOSE, 1, "120"),
    ]
    facts = review_facts(rows, [], THIS_MONDAY, TODAY, "this_week", "BLOOD_GLUCOSE").facts

    assert (facts["glucose_high_count"], facts["glucose_low_count"]) == (1, 1)


def test_no_record_is_no_data_with_week_for_fallback() -> None:
    result = review_facts(this_week_rows(), [], THIS_MONDAY, TODAY, "this_week", "WEIGHT")

    assert (result.status, result.reason) == ("no_data", "NO_RECORD")
    assert (
        record_review_fallback(result)
        == "이번 주(11월 30일 ~ 12월 6일)에는 체중 기록이 없어요. 기록 탭에서 남겨 볼 수 있어요."
    )


def test_fallback_from_facts_only() -> None:
    result = review_facts(this_week_rows(), [], THIS_MONDAY, TODAY, "this_week", None)

    text = record_review_fallback(result)

    assert text.startswith("이번 주(11월 30일 ~ 12월 6일) 기록이에요.")
    assert "걸음 수는 1일 기록했고 하루 평균 6000보예요." in text
    assert "혈압은 2번 재서 평균 155/88.5예요." in text
    assert "180/120 이상으로 잰 적이 1번 있어요." in text


def test_fallback_sums_alcohol_and_exercise_and_glucose_alert() -> None:
    rows = [
        log(HealthLogType.ALCOHOL, 30, "2"),
        log(HealthLogType.ALCOHOL, 1, "1.5"),
        log(HealthLogType.EXERCISE, 1, "30"),
        log(HealthLogType.BLOOD_GLUCOSE, 1, "310"),
    ]
    text = record_review_fallback(review_facts(rows, [], THIS_MONDAY, TODAY, "last_week", None))

    assert text.startswith("지난주(11월 30일 ~ 12월 6일) 기록이에요.")
    assert "음주는 2번 기록했고 모두 3.5잔이에요." in text
    assert "운동은 1번 기록했고 모두 30분이에요." in text
    assert text.endswith(
        "혈당이 300 이상이었던 적이 1번 있어요. 공복이나 식후 2시간에 한 번 더 재 보시고, 다시 재도 높으면 진료를 받아 보세요."
    )


def test_alert_rules_put_thresholds_into_facts_for_number_check() -> None:
    # 숫자 대조(공통 틀 4절)는 facts 안 숫자만 허용 → "180/120 이상"을 말하려면 기준값도 facts에 있어야 함
    bp = review_facts(this_week_rows(), [], THIS_MONDAY, TODAY, "this_week", "BLOOD_PRESSURE").facts
    steps = review_facts(this_week_rows(), [], THIS_MONDAY, TODAY, "this_week", "STEPS").facts
    glucose_rows = [log(HealthLogType.BLOOD_GLUCOSE, 30, "120")]
    glucose = review_facts(glucose_rows, [], THIS_MONDAY, TODAY, "this_week", None).facts

    # 기준값만 말하면 "당뇨 기준"처럼 읽혀서 뜻을 같이 넘김 (12/15 성은 배포 점검: 당뇨 기준은 공복 126)
    meaning = " (다시 재 보기를 권하는 값이에요. 병을 가리는 기준은 아니에요)"
    assert bp["alert_rules"] == {"severe_bp": "180/120 이상" + meaning}
    assert "alert_rules" not in steps
    assert glucose["alert_rules"] == {"glucose_high": "300 이상" + meaning, "glucose_low": "70 미만" + meaning}


def test_this_week_compares_with_last_week_until_same_weekday() -> None:
    # 수요일에 물으면 지난주도 수요일까지만 (지연 #357 리뷰 : 3일치 합계 vs 7일치 합계면 거의 항상 DOWN)
    this_week = [log(HealthLogType.ALCOHOL, 30, "2")]
    last_week = [log(HealthLogType.ALCOHOL, 25, "3"), log(HealthLogType.ALCOHOL, 27, "7")]  # 수요일, 금요일

    facts = review_facts(this_week, last_week, THIS_MONDAY, TODAY, "this_week", "ALCOHOL").facts

    assert facts["vs_last_week_range"] == "11월 23일 ~ 11월 25일"
    assert facts["compare_name"] == "지난주 같은 요일까지"
    assert facts["vs_last_week"] == {"ALCOHOL": {"total": {"direction": "DOWN", "difference": 1.0}}}


def test_last_week_compares_whole_weeks() -> None:
    last = [log(HealthLogType.ALCOHOL, 23, "2")]
    before = [log(HealthLogType.ALCOHOL, 16, "3"), log(HealthLogType.ALCOHOL, 22, "7")]  # 그 전 주 월요일, 일요일

    facts = review_facts(last, before, date(2026, 11, 23), TODAY, "last_week", "ALCOHOL").facts

    assert facts["vs_last_week_range"] == "11월 16일 ~ 11월 22일"
    # 지난주를 물으면 비교한 주는 "그 전 주". LLM이 둘 다 "지난주"라고 부르던 것 (12/15 운영 확인)
    assert facts["compare_name"] == "그 전 주"
    assert facts["vs_last_week"] == {"ALCOHOL": {"total": {"direction": "DOWN", "difference": 8.0}}}


def test_glucose_guide_matches_record_screen_only_when_counted() -> None:
    # 기록 화면 GlucoseAlertCard(#349)와 같은 안내. 15분, 2시간도 숫자 대조에 걸리지 않게 facts에 넣음
    low = review_facts([log(HealthLogType.BLOOD_GLUCOSE, 30, "65")], [], THIS_MONDAY, TODAY, "this_week", None)
    normal = review_facts([log(HealthLogType.BLOOD_GLUCOSE, 30, "110")], [], THIS_MONDAY, TODAY, "this_week", None)

    assert set(low.facts["glucose_guide"]) == {"low"}
    assert "glucose_guide" not in normal.facts
    assert record_review_fallback(low).endswith(
        "혈당이 70 미만이었던 적이 1번 있어요. 삼키기 어려우면 음식이나 음료를 주지 말고 바로 119에 연락하세요. "
        "삼킬 수 있으면 주스를 반 컵 정도 마시고 15분쯤 쉰 뒤 다시 재 보세요. "
        "다시 재도 낮거나 어지럼, 식은땀, 손 떨림 같은 증상이 있으면 진료를 받아 보세요."
    )


def test_this_week_comparison_ignores_records_after_today() -> None:
    # 기록은 5분 뒤까지 저장됨 → 자정 직전에 저장한 "내일" 기록이 이번 주 비교에만 섞이지 않게 (#357 CodeRabbit)
    this_week = [log(HealthLogType.ALCOHOL, 30, "1", hour=10), log(HealthLogType.ALCOHOL, 30, "2", hour=11)]
    this_week[0].measured_at = datetime(2026, 12, 2, 9, tzinfo=KST)  # 수요일 (오늘)
    this_week[1].measured_at = datetime(2026, 12, 3, 0, 1, tzinfo=KST)  # 목요일 00:01 (5분 안 미래)
    last_week = [log(HealthLogType.ALCOHOL, 25, "1"), log(HealthLogType.ALCOHOL, 26, "2")]  # 11/25 수, 11/26 목

    facts = review_facts(this_week, last_week, THIS_MONDAY, TODAY, "this_week", "ALCOHOL").facts

    assert facts["vs_last_week"] == {"ALCOHOL": {"total": {"direction": "SAME", "difference": 0.0}}}


def test_fallback_says_change_from_previous_week_without_judging() -> None:
    # facts의 vs_last_week도 기본 문장에 (LLM이 실패해도 비교가 나가게). 늘었다·줄었다만, 좋다·나쁘다는 안 씀
    last = [log(HealthLogType.BLOOD_PRESSURE, 23, "134", "85.3"), log(HealthLogType.STEPS, 23, "5000")]
    rows = [log(HealthLogType.BLOOD_PRESSURE, 30, "130.5", "85"), log(HealthLogType.STEPS, 30, "6000")]

    this_week = record_review_fallback(review_facts(rows, last, THIS_MONDAY, TODAY, "this_week", None))
    last_week = record_review_fallback(review_facts(rows, last, THIS_MONDAY, TODAY, "last_week", None))

    assert "지난주 같은 요일까지보다 혈압은 수축기 3.5 줄었고, 이완기 0.3 줄었어요." in this_week
    assert "지난주 같은 요일까지보다 걸음 수는 하루 평균 1000보 늘었어요." in this_week
    assert "그 전 주보다 혈압은 수축기 3.5 줄었고, 이완기 0.3 줄었어요." in last_week
    for word in ("좋아졌", "나빠졌", "개선", "악화"):
        assert word not in this_week


def test_fallback_change_sentence_for_same_and_totals() -> None:
    last = [log(HealthLogType.ALCOHOL, 23, "3"), log(HealthLogType.WEIGHT, 23, "70")]
    rows = [log(HealthLogType.ALCOHOL, 30, "1"), log(HealthLogType.WEIGHT, 30, "70")]

    text = record_review_fallback(review_facts(rows, last, THIS_MONDAY, TODAY, "this_week", None))

    assert "지난주 같은 요일까지보다 음주는 합계 2잔 줄었어요." in text
    assert "지난주 같은 요일까지보다 체중은 평균이 같아요." in text


def test_week_comparison_is_shared_by_dashboard_and_chatbot() -> None:
    # 7-3 logs[종류].vs_last_week도 같은 함수 (M07 "지난주보다", 12/15 지연). 그래프 숫자와 챗봇 답이 늘 같게
    this_week = [log(HealthLogType.ALCOHOL, 30, "2"), log(HealthLogType.CONDITION, 30, "2")]
    last_week = [
        log(HealthLogType.ALCOHOL, 25, "3"),
        log(HealthLogType.ALCOHOL, 27, "7"),
        log(HealthLogType.CONDITION, 23, "0"),
    ]

    # 이번 주(오늘 수요일)는 지난주도 수요일까지만, 컨디션은 비교 안 함
    current = week_comparison(this_week, last_week, THIS_MONDAY, TODAY)
    # 다 끝난 주를 보면 그 전 주 7일 전체
    past = week_comparison(this_week, last_week, THIS_MONDAY, TODAY + timedelta(days=7))

    assert current == {"ALCOHOL": {"total": {"direction": "DOWN", "difference": 1.0}}}
    assert past == {"ALCOHOL": {"total": {"direction": "DOWN", "difference": 8.0}}}


def test_week_comparison_skips_records_after_today_for_future_week() -> None:
    # 일요일 밤에 5분 미래로 저장된 월요일 기록이 미래 주 조회에서 비교로 잡히면 안 됨 (#414 지연, CodeRabbit)
    sunday = THIS_MONDAY - timedelta(days=1)
    next_week = [log(HealthLogType.WEIGHT, 30, "71.0", hour=0)]
    this_week = [log(HealthLogType.WEIGHT, 29, "70.0")]

    assert week_comparison(next_week, this_week, THIS_MONDAY, sunday) == {}


def test_date_info_tells_llm_what_today_is() -> None:
    # LLM은 오늘을 모름 → 날짜를 숫자로만 넘기지 말고 메타데이터로 (12/15 멘토링). 아직 안 온 날을 빠진 날로 말하던 것의 뿌리
    this_week = review_facts([log(HealthLogType.STEPS, 30, "5000")], [], THIS_MONDAY, TODAY, "this_week", None).facts
    last_week = review_facts([log(HealthLogType.STEPS, 23, "5000")], [], date(2026, 11, 23), TODAY, "last_week", None)

    assert this_week["date_info"] == {
        "today": "12월 2일 수요일",
        "days_passed": "이번 주 3일째 (11월 30일 ~ 12월 2일)",
        "not_yet": "12월 3일 ~ 12월 6일",
    }
    assert last_week.facts["date_info"] == {"today": "12월 2일 수요일", "days_passed": "끝난 주 (7일 모두 지남)"}


def test_date_info_is_there_even_without_records() -> None:
    facts = review_facts([], [], THIS_MONDAY, TODAY, "this_week", "STEPS").facts

    assert facts["date_info"]["today"] == "12월 2일 수요일"


def test_date_info_on_sunday_has_no_future_days() -> None:
    sunday = THIS_MONDAY + timedelta(days=6)
    facts = review_facts([log(HealthLogType.STEPS, 30, "5000")], [], THIS_MONDAY, sunday, "this_week", None).facts

    assert facts["date_info"] == {"today": "12월 6일 일요일", "days_passed": "이번 주 7일째 (11월 30일 ~ 12월 6일)"}
