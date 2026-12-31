"""챗봇 "기록 돌아보기" Tool에 넘길 서버 계산 (12/8 건강 도우미 챗봇 가드레일 규칙표).

숫자와 판정은 서버가 정하고 LLM은 문장만 씀. 메모는 다루지 않음(자유 입력이라 Tool로 안 넘김).
- 혈압 180/120 이상: 검진 구간 SEVERE와 같은 기준 (#291 화면 카드와 같은 값). 집 혈압에는 그 밖의 판정을 하지 않음
  (검진 기준 140/90과 가정혈압 기준이 달라서)
- 지난주 대비: 차이(부호 없음)와 방향(UP, DOWN, SAME)만. 좋아졌다/나빠졌다는 정하지 않음.
  음주, 운동은 주간 합계, 혈압은 수축기와 이완기, 나머지는 평균을 비교 (무엇을 비교했는지 키 이름에 드러냄)
- 기록 빠진 날: 그 주 월요일부터 오늘(KST)까지, 미래 날짜는 셈하지 않음
- 혈당 300 이상, 70 미만: 기록 화면 안내 카드(#349 recordTypes.ts)와 같은 기준. 횟수만 넘기고 판정 문장은 안 넣음
- 컨디션(좋음 2, 보통 1, 나쁨 0)은 평균 대신 날 수로 넘김. 지난주 비교도 안 함 (코드 평균은 뜻이 없어서)
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Final, Literal, Protocol

from app.models.health_logs import HealthLog, HealthLogType
from app.services.dashboard_rules import kst_date, round1, summarize_week_logs
from app.services.prediction.checkup_bands import BloodPressureBand, diastolic_band, systolic_band

DAYS_IN_WEEK: Final = 7
GLUCOSE_HIGH: Final = Decimal(300)  # 이 값 이상 (공식 기준이 아니라 "많이 높음", #349)
GLUCOSE_LOW: Final = Decimal(70)  # 이 값 미만 (저혈당)

SEVERE_BP_TEXT: Final = "180/120 이상"
GLUCOSE_HIGH_TEXT: Final = f"{GLUCOSE_HIGH} 이상"
GLUCOSE_LOW_TEXT: Final = f"{GLUCOSE_LOW} 미만"
# LLM에 넘기는 기준값에 붙이는 뜻. 값만 넘기면 "당뇨 기준"처럼 읽힘 (12/15 성은 배포 점검, 당뇨 진단 기준은 공복 126)
# "진단"은 답 검사 금지어라 쓰지 않음 (#437 리뷰)
ALERT_MEANING: Final = " (다시 재 보기를 권하는 값이에요. 병을 가리는 기준은 아니에요)"

# 기록 화면 안내 카드와 같은 문구 (frontend GlucoseAlertCard.tsx, #349). 고칠 때 두 곳을 같은 PR에서
GLUCOSE_HIGH_GUIDE: Final = "공복이나 식후 2시간에 한 번 더 재 보시고, 다시 재도 높으면 진료를 받아 보세요."
GLUCOSE_LOW_GUIDE: Final = (
    "삼키기 어려우면 음식이나 음료를 주지 말고 바로 119에 연락하세요. "
    "삼킬 수 있으면 주스를 반 컵 정도 마시고 15분쯤 쉰 뒤 다시 재 보세요. "
    "다시 재도 낮거나 어지럼, 식은땀, 손 떨림 같은 증상이 있으면 진료를 받아 보세요."
)
SEVERE_BP_GUIDE: Final = "다시 재 봐도 비슷하면 진료를 받아 보세요."

PeriodArg = Literal["this_week", "last_week"]
DailyLogType = Literal["BLOOD_PRESSURE", "BLOOD_GLUCOSE", "STEPS", "WEIGHT", "ALCOHOL", "EXERCISE", "CONDITION"]
# 하루 기록 7종 (주간 기록 6종은 이 Tool에서 다루지 않음)
DAILY_LOG_TYPES: Final[tuple[DailyLogType, ...]] = (
    "BLOOD_PRESSURE",
    "BLOOD_GLUCOSE",
    "STEPS",
    "WEIGHT",
    "ALCOHOL",
    "EXERCISE",
    "CONDITION",
)
LABELS: Final[dict[str, str]] = {
    "BLOOD_PRESSURE": "혈압",
    "BLOOD_GLUCOSE": "혈당",
    "STEPS": "걸음 수",
    "WEIGHT": "체중",
    "ALCOHOL": "음주",
    "EXERCISE": "운동",
    "CONDITION": "컨디션",
}
PERIOD_LABELS: Final[dict[str, str]] = {"this_week": "이번 주", "last_week": "지난주"}
# 비교한 주를 답에서 부르는 이름. 지난주를 물으면 비교한 주는 "그 전 주" (둘 다 "지난주"라고 부르던 것, 12/15 운영 확인)
COMPARE_NAMES: Final[dict[str, str]] = {"this_week": "지난주 같은 요일까지", "last_week": "그 전 주"}


def is_severe_blood_pressure(systolic: Decimal, diastolic: Decimal | None) -> bool:
    """수축기 180 이상 또는 이완기 120 이상 (검진 SEVERE). 이완기가 없으면 판단하지 않음."""
    if diastolic is None:
        return False
    return BloodPressureBand.SEVERE in (systolic_band(systolic), diastolic_band(diastolic))


def count_severe_blood_pressure(rows: Sequence[HealthLog]) -> int:
    """혈압 기록 중 180/120 이상인 횟수 (다른 종류는 안 셈)."""
    return sum(
        row.log_type == HealthLogType.BLOOD_PRESSURE and is_severe_blood_pressure(row.value, row.value2) for row in rows
    )


def missing_days(rows: Sequence[HealthLog], log_type: HealthLogType, week_start: date, today: date) -> list[date]:
    """그 주 월요일부터 어제까지 이 종류의 기록이 하나도 없는 날 (하루 여러 번 재도 하루로 셈).

    오늘은 아직 안 끝나서 빠진 날로 세지 않음 (12/17 운영 확인 : "오늘(17일)까지 기록이 없어요"). 오늘은 not_logged_today로 따로.
    """
    logged = {kst_date(row.measured_at) for row in rows if row.log_type == log_type}
    last_day = min(today - timedelta(days=1), week_start + timedelta(days=DAYS_IN_WEEK - 1))
    days = (week_start + timedelta(days=offset) for offset in range((last_day - week_start).days + 1))
    return [day for day in days if day not in logged]


def not_logged_today(rows: Sequence[HealthLog], kinds: Iterable[str], week_start: date, today: date) -> list[str]:
    """오늘이 그 주 안이면 오늘 아직 기록이 없는 종류. 지난 주차는 오늘이 주 밖이라 빈 목록."""
    if not week_start <= today < week_start + timedelta(days=DAYS_IN_WEEK):
        return []
    logged_today = {row.log_type.value for row in rows if kst_date(row.measured_at) == today}
    return [kind for kind in kinds if kind not in logged_today]


def direction_of(difference: Decimal) -> str:
    return "UP" if difference > 0 else "DOWN" if difference < 0 else "SAME"


def difference_item(current: float, previous: float) -> dict[str, Any]:
    """차이는 부호 없이, 방향은 direction으로만 (LLM이 "3 낮아졌어요"라고 써도 숫자 검사에 안 걸리게, #314 리뷰).

    0.05는 올림 (dashboard_rules.round1, 7-3 평균과 같은 반올림).
    """
    difference = Decimal(str(current)) - Decimal(str(previous))
    return {"direction": direction_of(difference), "difference": round1(abs(difference))}


def compared_measures(item: Mapping[str, Any]) -> dict[str, float]:
    """summarize_week_logs 한 종류 → 비교할 값 이름과 값. 혈압은 수축기·이완기, 합계가 있으면 합계, 아니면 평균."""
    if item.get("avg_value2") is not None:
        return {"systolic": item["avg_value"], "diastolic": item["avg_value2"]}
    if item.get("total_value") is not None:
        return {"total": item["total_value"]}
    return {"average": item["avg_value"]} if item.get("avg_value") is not None else {}


def compare_weeks(this_week: Mapping[str, Any], last_week: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """summarize_week_logs 두 주치 → 두 주 모두 기록한 종류만 값마다 차이와 방향.

    한쪽 주에만 있는 종류나 값은 비교하지 않음 (없는 값을 지어내지 않음).
    """
    result: dict[str, dict[str, Any]] = {}
    for log_type, current in this_week.items():
        previous = last_week.get(log_type)
        if previous is None:
            continue
        current_values, previous_values = compared_measures(current), compared_measures(previous)
        item = {
            name: difference_item(value, previous_values[name])
            for name, value in current_values.items()
            if name in previous_values
        }
        if item:
            result[log_type] = item
    return result


def is_glucose_high(value: Decimal) -> bool:
    return value >= GLUCOSE_HIGH


def is_glucose_low(value: Decimal) -> bool:
    return value < GLUCOSE_LOW


def day_text(day: date) -> str:
    """LLM이 그대로 말할 수 있는 날짜 ("12월 3일"). ISO 문자열보다 숫자 대조가 쉬움."""
    return f"{day.month}월 {day.day}일"


WEEKDAY_NAMES: Final = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")


def date_info(week_start: date, today: date, period: PeriodArg) -> dict[str, str]:
    """LLM이 오늘이 언제인지 알게 넘기는 날짜 메타데이터 (12/15 멘토링 : LLM은 원래 오늘을 모름, 날짜는 메타데이터로).

    이번 주면 며칠째인지와 아직 안 온 날을 같이 넘겨서 "나머지 날은 기록이 없어요" 같은 말을 뿌리부터 막음.
    """
    info = {"today": f"{day_text(today)} {WEEKDAY_NAMES[today.weekday()]}"}
    if period == "last_week":
        info["days_passed"] = "끝난 주 (7일 모두 지남)"
        return info
    week_end = week_start + timedelta(days=DAYS_IN_WEEK - 1)
    passed = (today - week_start).days + 1
    info["days_passed"] = f"이번 주 {passed}일째 ({day_text(week_start)} ~ {day_text(today)})"
    if today < week_end:
        tomorrow = today + timedelta(days=1)
        info["not_yet"] = f"{day_text(tomorrow)} ~ {day_text(week_end)}"
    return info


def week_text(week_start: date) -> str:
    return f"{day_text(week_start)} ~ {day_text(week_start + timedelta(days=DAYS_IN_WEEK - 1))}"


def compare_end(week_start: date, today: date, period: str) -> date:
    """그 전 주를 어디까지 비교할지 (마지막 날 포함).

    이번 주는 아직 안 끝나서 그 전 주도 같은 요일까지만 (수요일에 물으면 월~수끼리, 지연 #357 리뷰).
    지난주는 다 끝난 주라 그 전 주 7일 전체와 비교.
    """
    previous_start = week_start - timedelta(days=DAYS_IN_WEEK)
    if period == "this_week":
        return previous_start + timedelta(days=min((today - week_start).days, DAYS_IN_WEEK - 1))
    return week_start - timedelta(days=1)


def period_of(week_start: date, today: date) -> PeriodArg:
    """그 주가 아직 진행 중이면 this_week (같은 요일까지 비교), 다 끝났으면 last_week (7일 전체)."""
    return "this_week" if week_start <= today < week_start + timedelta(days=DAYS_IN_WEEK) else "last_week"


def week_comparison(
    rows: Sequence[HealthLog], last_rows: Sequence[HealthLog], week_start: date, today: date
) -> dict[str, dict[str, Any]]:
    """그 주와 그 전 주 하루 기록 → 종류마다 값별 차이와 방향 (챗봇 기록 Tool과 7-3 logs[종류].vs_last_week가 같이 씀).

    진행 중인 주는 그 전 주도 같은 요일까지만, 두 주 모두 오늘 이후 기록은 뺌 (5분 안 미래 저장, #357).
    컨디션은 코드(0~2) 평균이라 비교하지 않음.
    """
    previous_start = week_start - timedelta(days=DAYS_IN_WEEK)
    until = min(compare_end(week_start, today, period_of(week_start, today)), today)
    # 미래 주(다음 월요일)를 조회해도 오늘 이후 기록은 빼야 해서 today에서 끊음 (#414 지연, CodeRabbit)
    this_until = min(week_start + (until - previous_start), today)
    last_summary = summarize_week_logs([row for row in last_rows if kst_date(row.measured_at) <= until])
    this_summary = summarize_week_logs([row for row in rows if kst_date(row.measured_at) <= this_until])
    return compare_weeks({kind: item for kind, item in this_summary.items() if kind != "CONDITION"}, last_summary)


def condition_days(rows: Sequence[HealthLog]) -> dict[str, int]:
    values = [row.value for row in rows if row.log_type == HealthLogType.CONDITION]
    return {
        "days_logged": len(values),
        "good_days": sum(value == 2 for value in values),
        "normal_days": sum(value == 1 for value in values),
        "bad_days": sum(value == 0 for value in values),
    }


def record_item(log_type: str, item: Mapping[str, Any], rows: Sequence[HealthLog]) -> dict[str, Any]:
    """summarize_week_logs 한 종류 → LLM에 넘길 키만 (last_measured_at 같은 안 쓸 값은 뺌, 계약 문서 4절 9)."""
    if log_type == "CONDITION":
        return condition_days(rows)
    if log_type == "STEPS":
        return {"days_logged": item["days_logged"], "avg": item["avg_value"]}
    if log_type == "BLOOD_PRESSURE":
        return {"count": item["count"], "systolic_avg": item["avg_value"], "diastolic_avg": item["avg_value2"]}
    if item.get("total_value") is not None:
        return {"count": item["count"], "total": item["total_value"]}
    return {"count": item["count"], "avg": item["avg_value"]}


@dataclass(frozen=True)
class RecordReviewFacts:
    """Tool 결과의 알맹이. Tool이 공통 틀 ToolResult로 그대로 옮겨 담음 (챌린지 Tool과 같은 방식)."""

    status: Literal["ok", "no_data"]
    facts: dict[str, Any] = field(default_factory=dict)
    reason: Literal["NO_RECORD"] | None = None


def review_facts(
    rows: Sequence[HealthLog],
    last_rows: Sequence[HealthLog],
    week_start: date,
    today: date,
    period: PeriodArg,
    log_type: DailyLogType | None,
) -> RecordReviewFacts:
    """그 주 기록(rows)과 그 전 주 기록(last_rows) → facts.

    log_type을 고르면 그 종류만 넣음 ("걸음 수 어땠어?"에 혈압 숫자가 섞이지 않게).
    고른 종류(안 고르면 하루 기록 전체)에 기록이 없으면 no_data NO_RECORD. 메모는 어디에도 안 넣음.
    """
    kinds = (log_type,) if log_type else DAILY_LOG_TYPES
    rows = [row for row in rows if row.log_type in kinds]
    summary = summarize_week_logs(rows)
    base = {"period": period, "week": week_text(week_start), "date_info": date_info(week_start, today, period)}
    if not summary:
        return RecordReviewFacts("no_data", {**base, "log_type": log_type}, "NO_RECORD")

    records = {
        kind: record_item(kind, item, [row for row in rows if row.log_type == kind]) for kind, item in summary.items()
    }
    facts: dict[str, Any] = {**base, "records": records}
    if "BLOOD_PRESSURE" in records:
        facts["severe_bp_count"] = count_severe_blood_pressure(rows)
    if "BLOOD_GLUCOSE" in records:
        glucose = [row.value for row in rows if row.log_type == HealthLogType.BLOOD_GLUCOSE]
        facts["glucose_high_count"] = sum(is_glucose_high(value) for value in glucose)
        facts["glucose_low_count"] = sum(is_glucose_low(value) for value in glucose)
    alert_rules = {
        **({"severe_bp": SEVERE_BP_TEXT + ALERT_MEANING} if "BLOOD_PRESSURE" in records else {}),
        **(
            {"glucose_high": GLUCOSE_HIGH_TEXT + ALERT_MEANING, "glucose_low": GLUCOSE_LOW_TEXT + ALERT_MEANING}
            if "BLOOD_GLUCOSE" in records
            else {}
        ),
    }
    guide = {
        **({"high": GLUCOSE_HIGH_GUIDE} if facts.get("glucose_high_count") else {}),
        **({"low": GLUCOSE_LOW_GUIDE} if facts.get("glucose_low_count") else {}),
    }
    if guide:
        facts["glucose_guide"] = guide  # 안내 문장 속 15분, 2시간도 숫자 대조에 걸리지 않게
    if alert_rules:
        # 숫자 대조(공통 틀 4절)는 facts 안 숫자만 허용해서, LLM이 "180/120 이상"이라고 말하려면 기준값도 facts에 있어야 함
        facts["alert_rules"] = alert_rules
    facts["missing_dates"] = {
        kind: [day_text(day) for day in missing_days(rows, HealthLogType(kind), week_start, today)] for kind in records
    }
    if pending := not_logged_today(rows, records, week_start, today):
        facts["not_logged_today"] = pending  # 빠진 날이 아니라 "오늘은 아직 기록 전"
    previous_start = week_start - timedelta(days=DAYS_IN_WEEK)
    until = compare_end(week_start, today, period)
    facts["vs_last_week_range"] = f"{day_text(previous_start)} ~ {day_text(until)}"
    facts["compare_name"] = COMPARE_NAMES[period]
    facts["vs_last_week"] = week_comparison(rows, last_rows, week_start, today)
    if note := compare_note(records, facts["vs_last_week"], facts["compare_name"]):
        # 비교가 빠진 종류를 조용히 넘기지 않게 (12/21 월요일 운영 확인). not_counted라 LLM은 안 보고 답 끝에 그대로 붙음
        facts["not_counted"] = [note]
    return RecordReviewFacts("ok", facts)


def compare_note(records: Mapping[str, Any], compared: Mapping[str, Any], compare_name: str) -> str | None:
    """그 주엔 있는데 비교할 주엔 없어서 vs_last_week에 빠진 종류 한 문장. 컨디션은 원래 비교하지 않아 뺌."""
    missing = [LABELS[kind] for kind in records if kind != "CONDITION" and kind not in compared]
    if not missing:
        return None
    return f"{compare_name}는 {', '.join(missing)} 기록이 없어서 비교할 수 없어요."


def number_text(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def record_sentence(log_type: str, item: Mapping[str, Any]) -> str:
    if log_type == "CONDITION":
        return (
            f"컨디션은 {item['days_logged']}일 기록했어요"
            f"(좋음 {item['good_days']}일, 보통 {item['normal_days']}일, 나쁨 {item['bad_days']}일)."
        )
    if log_type == "STEPS":
        return f"걸음 수는 {item['days_logged']}일 기록했고 하루 평균 {number_text(item['avg'])}보예요."
    if log_type == "BLOOD_PRESSURE":
        average_text = f"{number_text(item['systolic_avg'])}/{number_text(item['diastolic_avg'])}"
        return f"혈압은 {item['count']}번 재서 평균 {average_text}예요."
    if log_type == "BLOOD_GLUCOSE":
        return f"혈당은 {item['count']}번 재서 평균 {number_text(item['avg'])}mg/dL이에요."
    if log_type == "WEIGHT":
        return f"체중은 {item['count']}번 재서 평균 {number_text(item['avg'])}kg이에요."
    subject, unit = ("음주는", "잔") if log_type == "ALCOHOL" else ("운동은", "분")
    return f"{subject} {item['count']}번 기록했고 모두 {number_text(item['total'])}{unit}이에요."


# 지난주 대비 문장 (기본 문장용): 종류 → (주어, 비교한 값 이름, 단위). 혈압은 따로 (수축기·이완기)
COMPARE_WORDS: Final[dict[str, tuple[str, str, str]]] = {
    "STEPS": ("걸음 수는", "하루 평균", "보"),
    "WEIGHT": ("체중은", "평균", "kg"),
    "BLOOD_GLUCOSE": ("혈당은", "평균", "mg/dL"),
    "ALCOHOL": ("음주는", "합계", "잔"),
    "EXERCISE": ("운동은", "합계", "분"),
}
COMPARE_BASE: Final[dict[str, str]] = {"this_week": "지난주 같은 요일까지보다", "last_week": "그 전 주보다"}


def subject_particle(word: str) -> str:
    """받침 있으면 "이", 없으면 "가" ("평균이", "합계가")."""
    return "이" if (ord(word[-1]) - 0xAC00) % 28 else "가"


def change_text(item: Mapping[str, Any], unit: str, *, is_last: bool) -> str:
    """{"direction", "difference"} → "3.5 줄었어요" / "3.5 줄었고". 늘었다·줄었다만 말하고 좋고 나쁨은 안 붙임."""
    if item["direction"] == "SAME":
        return "같아요" if is_last else "같았고"
    verb = "늘었" if item["direction"] == "UP" else "줄었"
    return f"{number_text(item['difference'])}{unit} {verb}{'어요' if is_last else '고'}"


def comparison_sentence(log_type: str, measures: Mapping[str, Mapping[str, Any]], base: str) -> str | None:
    if log_type == "BLOOD_PRESSURE":
        systolic, diastolic = measures["systolic"], measures["diastolic"]
        first = (
            "수축기는 같았고"
            if systolic["direction"] == "SAME"
            else f"수축기 {change_text(systolic, '', is_last=False)}"
        )
        last = (
            "이완기는 같아요"
            if diastolic["direction"] == "SAME"
            else f"이완기 {change_text(diastolic, '', is_last=True)}"
        )
        return f"{base} 혈압은 {first}, {last}."
    words = COMPARE_WORDS.get(log_type)
    if words is None:
        return None
    subject, measure_name, unit = words
    item = next(iter(measures.values()))
    if item["direction"] == "SAME":
        return f"{base} {subject} {measure_name}{subject_particle(measure_name)} 같아요."
    return f"{base} {subject} {measure_name} {change_text(item, unit, is_last=True)}."


class FactsResult(Protocol):
    """기본 문장이 읽는 결과 모양. RecordReviewFacts와 공통 틀 ToolResult가 둘 다 맞음 (읽기만)."""

    @property
    def status(self) -> str: ...

    @property
    def facts(self) -> dict[str, Any]: ...


def record_review_fallback(result: FactsResult) -> str:
    """LLM 없이 쓰는 기본 문장 (공통 틀 7절). facts만 보고 만듦. 좋아졌다, 나빠졌다는 말하지 않음.

    지난주 대비(vs_last_week)도 늘었다·줄었다로 한 줄씩 (LLM이 실패해도 비교가 나가게, 12/11 실제 DB 확인 뒤)
    """
    facts = result.facts
    head = f"{PERIOD_LABELS[facts['period']]}({facts['week']})"
    if result.status == "no_data":
        label = LABELS.get(facts.get("log_type") or "")
        what = f"{label} 기록" if label else "남긴 기록"
        return f"{head}에는 {what}이 없어요. 기록 탭에서 남겨 볼 수 있어요."

    sentences = [f"{head} 기록이에요."]
    sentences += [record_sentence(kind, item) for kind, item in facts["records"].items()]
    base = COMPARE_BASE[facts["period"]]
    sentences += [
        sentence
        for kind, measures in facts.get("vs_last_week", {}).items()
        if (sentence := comparison_sentence(kind, measures, base)) is not None
    ]
    if facts.get("severe_bp_count"):
        sentences.append(f"{SEVERE_BP_TEXT}으로 잰 적이 {facts['severe_bp_count']}번 있어요. {SEVERE_BP_GUIDE}")
    if facts.get("glucose_high_count"):
        sentences.append(
            f"혈당이 {GLUCOSE_HIGH_TEXT}이었던 적이 {facts['glucose_high_count']}번 있어요. {GLUCOSE_HIGH_GUIDE}"
        )
    if facts.get("glucose_low_count"):
        sentences.append(
            f"혈당이 {GLUCOSE_LOW_TEXT}이었던 적이 {facts['glucose_low_count']}번 있어요. {GLUCOSE_LOW_GUIDE}"
        )
    return " ".join(sentences)
