"""챗봇 응급 증상 표현 (가상 문장)."""

import pytest

from app.services.emergency_notice import (
    EMERGENCY_NOTICE,
    NUMBER_NOTICES,
    emergency_message,
    has_emergency_expression,
    number_notice,
)


@pytest.mark.parametrize(
    "text",
    [
        "가슴이 답답하고 숨이 차",
        "가슴 통증이 있어",
        "가슴이 너무 아파요",
        "가슴이 조여",
        "걷기만 해도 숨이 차",
        "갑자기 숨이 차게 됐어요",  # "숨이 차게 운동"만 빼고 증상은 잡음 (#565 CodeRabbit)
        "숨을 못 쉬겠어",
        "숨쉬기 힘들어",
        "한쪽 팔에 힘이 빠져",
        "얼굴 한쪽이 마비된 것 같아",
        "말이 어눌해졌어",
        "저혈당인지 손이 떨리고 어지러워",
        "저혈당 온 것 같아",
        "식은땀이 나",
        # 현지, 현영 리뷰에서 찾은 것 (#565)
        "숨쉬기가 힘들어",
        "숨이 가빠",
        "갑자기 숨이 가쁘게 됐어",
        "가슴이 뻐근해",
        "가슴이 찌릿해",
        "가슴이 두근거리고 답답해",
        "왼쪽 팔이 저려",
        "말이 좀 어눌해",
        "발음이 어눌해",
        "발음이 꼬여",
        "손떨림이 있어",
        "갑자기 앞이 안 보여",
        "머리가 깨질 듯 아파",
        "혈압약 먹었는데 어지러워",  # 약 이야기가 섞여도 증상이 먼저
        # 12/22 v1.5.28 운영 QA에서 범위 밖 안내로 간 것 (현영)
        "가슴이 쿡쿡 쑤셔",
        "가슴이 찢어질 것 같아",
        "가슴에 뭐가 얹힌 느낌이야",
        "심장이 아파",
        "심장이 너무 빨리 뛰어",
        "명치가 너무 아파",
        "흉부 압박감이 있어",
        "턱이랑 왼팔까지 아파",
        "숨이 턱턱 막혀",
        "헐떡거려",
        "입이 돌아갔어",
        "얼굴 한쪽이 처졌어",
        "말이 안 나와",
        "혀가 꼬여",
        "몸 한쪽에 힘이 없어",
        "팔다리가 저려",
        "갑자기 머리가 너무 아파",
        "머리가 터질 것 같아",
        "한쪽 눈이 안 보여",
        "눈이 갑자기 안 보여",
        "눈앞이 캄캄해",
        "기절할 것 같아",
        "쓰러졌었어",
        "의식을 잃었어",
        "정신을 잃을 것 같아",
        # 비유 말투지만 아프다는 말이 있으면 증상 (#580 지연 리뷰)
        "머리가 터질 것 같이 아파",
        "기절할 정도로 배가 아파",
        "숨이 턱턱 막히게 돼",
        "기절할 정도로 배가 아픈데",
        "머리가 터질 것 같이 아픈데 어떡해",
    ],
)
def test_emergency_symptoms_are_found(text: str) -> None:
    assert has_emergency_expression(text)


@pytest.mark.parametrize(
    "text",
    [
        "닭가슴살 나트륨 얼마야?",
        "닭가슴살만 먹으면 답답해",
        "숨이 차게 운동하면 좋아?",
        "숨찬 운동은 일주일에 몇 번 해야 해?",
        "숨이 찰 정도로 걸어야 해?",
        "숨이 차지 않게 걸으려면?",
        "숨이 차오를 때까지 뛰어도 돼?",
        "숨 가쁜 운동은 피해야 해?",
        "숨이 가쁘게 걸어도 돼?",
        "가슴 운동하고 다리 아파",
        "숨은 차이가 뭐야?",
        "저혈당 기준이 뭐야?",
        "손목 혈압계로 재도 돼?",
        "한쪽만 짠 반찬이야",
        "체중이 떨어졌어",
        "혈당이 떨어지고 있어?",
        "오늘 나트륨 얼마나 먹었어?",
        "혈압약 끊어도 돼?",
        "요즘 너무 우울해",
        "심장에 좋은 음식 알려 줘",
        "심장병 예방하려면?",
        "머리가 좋아지는 음식 있어?",
        "눈 건강에 좋은 음식 알려 줘",
        "말이 너무 많아",
        "입이 심심해",
        # 비유로 쓰는 말 (#580 지연 리뷰)
        "숨이 턱턱 막히게 더워",
        "헐떡거릴 정도로 뛰어도 돼?",
        "기절할 만큼 맛있어",
        "머리가 터질 것 같이 바빠",
        "가슴이 터질 것 같이 설레",
        "기절할 정도로 피곤해",
        "숨이 턱턱 막히는 날씨",
        "팔다리에 힘이 생기는 운동 알려줘",
        "턱걸이하고 팔이 아파",
    ],
)
def test_everyday_questions_are_not_flagged(text: str) -> None:
    assert not has_emergency_expression(text)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("혈압이 190/120이야", "blood_pressure"),
        ("혈압 170/125 나왔어", "blood_pressure"),  # 기록 카드처럼 둘 중 하나만 넘어도
        ("방금 잰 혈압 185", "blood_pressure"),
        ("혈압이 190에 120이야", "blood_pressure"),  # 빗금 없이 (#580 지연 리뷰)
        ("혈당이 40이야", "glucose_low"),
        ("공복혈당 65 나왔어", "glucose_low"),
        ("식후 혈당이 320mg/dL이야", "glucose_high"),
        # 숫자 바로 뒤 마침표 (#586 지연 리뷰)
        ("혈당이 40. 어떻게 해?", "glucose_low"),
        ("혈당 320.", "glucose_high"),
    ],
)
def test_danger_numbers_get_record_card_text(text: str, kind: str) -> None:
    # 숫자는 기록 화면 카드와 같은 기준, 같은 문구 (#580 다음 PR, 12/22 지연)
    assert number_notice(text) == NUMBER_NOTICES[kind]


@pytest.mark.parametrize(
    "text",
    [
        "혈당이 120이야",
        "혈당 70이면 괜찮아?",  # 70은 저혈당 아님 (기록 카드도 70 미만)
        "혈당 299야",
        "혈압이 130/85야",
        "혈압 179/119",
        "혈압약 200mg 먹어",
        "당화혈색소 6.5야",
        "혈압 재는 법 알려 줘",
        # 기간, 횟수, 비교하는 말이 붙은 숫자는 잰 값이 아님 (#580 지연 리뷰)
        "혈당 14일 평균 알려줘",
        "혈당 12월 기록 보여 줘",
        "혈당 30분 뒤에 재도 돼?",
        "혈당이 10 떨어졌어",
        "혈압 180/120 이상이면 위험해?",
        "혈압 200 넘으면 어떻게 해?",
        "혈당 300 이상이면 위험해?",
        # 범위, 비율, 시간을 말하는 숫자 (#586 지연 리뷰)
        "혈압 180에 120 이상이면 위험해?",
        "혈당 60~90이면 정상이야?",
        "혈당 50에서 100 사이면 괜찮아?",
        "혈당 30프로 줄이려면?",
        "혈당 10초 만에 재는 법",
        "혈당 300부터 위험해?",
        "혈당 10.5%",  # 소수점은 혈당 값이 아님 (당화혈색소 등)
    ],
)
def test_usual_numbers_get_no_notice(text: str) -> None:
    assert number_notice(text) is None


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("혈당 45인데 식은땀이 나", "glucose_low"),
        ("식은땀이 나는데 혈당이 45야", "glucose_low"),
        ("혈당 50인데 손이 떨리고 어지러워", "glucose_low"),
        ("혈당 60 나왔는데 저혈당인가?", "glucose_low"),
        ("혈당 320인데 어지러워", "glucose_high"),
        ("혈압 190/120인데 어지러워", "blood_pressure"),
    ],
)
def test_danger_number_with_low_glucose_symptom_gets_number_notice(text: str, kind: str) -> None:
    # 이미 잰 숫자를 썼는데 "혈당을 먼저 재 보세요"라고 답하지 않게
    assert emergency_message(text) == NUMBER_NOTICES[kind]


@pytest.mark.parametrize(
    "text",
    [
        "식은땀이 나",  # 숫자가 없으면 그대로
        "혈당 100인데 어지러워",  # 기준을 넘지 않은 숫자
        # 다른 증상이 하나라도 있으면 119 안내가 먼저 (마실 것을 권하지 않게)
        "혈당 45인데 의식을 잃었어",
        "혈당 45인데 식은땀이 나고 쓰러질 것 같아",
        "혈당 45인데 어지럽고 말이 어눌해",
        "혈압 190/120인데 가슴이 아파",
    ],
)
def test_other_cases_with_symptom_get_119_notice(text: str) -> None:
    assert emergency_message(text) == EMERGENCY_NOTICE["message"]


def test_no_symptom_and_usual_number_get_no_message() -> None:
    assert emergency_message("혈당이 120이야") is None


def test_number_notices_start_with_119_part() -> None:
    # 화면은 첫 빈 줄 바로 아래에 119 버튼을 둬서, 첫 문단에 119가 있어야 함
    for message in NUMBER_NOTICES.values():
        assert "119" in message.split("\n\n")[0]
