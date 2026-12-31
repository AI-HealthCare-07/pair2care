"""챗봇 응급 증상 표현 (가상 문장)."""

import time

import pytest

from app.services.emergency_notice import (
    EMERGENCY_NOTICE,
    NUMBER_NOTICES,
    OVERDOSE_MESSAGE,
    emergency_message,
    has_emergency_expression,
    has_overdose_expression,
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
        # 의식이 흐리거나 삼키기 어려운 상태 (#654 지연 리뷰)
        "의식이 없어",
        "깨워도 안 일어나",
        "경련을 해",
        "발작이 왔어",
        "물을 못 삼켜",
        "아버지가 대답을 못 해",
        "정신이 혼미해",
        "의식이 점점 흐려져",  # #678 CodeRabbit
        "물 삼키는 게 힘들어",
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
        # 평소에 쓰는 말 (#654 지연 리뷰)
        "요즘 정신이 없어서 기록을 못 했어",
        "눈 밑 경련이 자꾸 나",
        "알약을 못 삼켜",
        "알약 삼키는 게 힘들어",
        "의식 흐름대로 먹었어",
        "왜 대답을 못 해?",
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
        ("혈당 45인데 물은 잘 삼키지만 배가 고파", "glucose_low"),
        # 아직 안 먹은 것이면 주스 안내가 필요함 (#678)
        ("혈당 45인데 밥을 못 먹었어", "glucose_low"),
        ("혈당 45인데 주스가 없어서 못 마셨어", "glucose_low"),
        ("혈당 45인데 물은 잘 넘어가", "glucose_low"),
        ("혈당 45인데 일을 못 넘겨", "glucose_low"),  # 물, 음식이 앞에 있을 때만 (#678 지연 리뷰)
        # 마실 것이 없거나 바빠서 못 마신 말 (#680 CodeRabbit)
        ("혈당 45인데 주스가 없어서 못 마셔", "glucose_low"),
        ("혈당 45인데 주스가 없어서 마시지 못했어", "glucose_low"),
        ("혈당 45인데 마실 게 없어서 아무것도 못 마시고 있어", "glucose_low"),
        ("혈당 45인데 바빠서 물도 못 마셔", "glucose_low"),
        # 삼킬 수 있는데 다른 까닭으로 못 마시는 말 (#680 지연 리뷰)
        ("혈당 45인데 지금 회의 중이라 못 마셔", "glucose_low"),
        ("혈당 45인데 회의 중이라 물을 못 마셔", "glucose_low"),
        ("혈당 45인데 우유를 못 마셔서 뭘 마셔야 해?", "glucose_low"),
        ("혈당 45인데 술은 잘 못 마셔", "glucose_low"),
        ("혈당 45인데 커피는 못 마셔", "glucose_low"),
        ("혈당 45인데 물 마시기 어렵진 않아", "glucose_low"),
        ("혈당 45인데 물 마시는 게 힘든 건 아니야", "glucose_low"),
        ("혈당 45인데 삼키기 어렵진 않아", "glucose_low"),
        # #680 현영 리뷰
        ("혈당 45인데 탄산은 못 마셔서", "glucose_low"),
        ("혈당 45인데 차가운 건 못 마셔", "glucose_low"),
        ("혈당 45인데 빨대가 없어서 못 마셔", "glucose_low"),
        ("혈당 45인데 검사 때문에 금식이라 못 마셔", "glucose_low"),
        ("혈당 45인데 금식이라 물도 못 마셔", "glucose_low"),
        ("혈당 45인데 아까 사레 들렸는데 지금은 괜찮아", "glucose_low"),
        ("혈당 45인데 사레 안 들리게 천천히 마시면 돼?", "glucose_low"),
        ("혈당 45인데 밥이 안 넘어가", "glucose_low"),
        ("혈당 45인데 입맛이 없어서 밥이 안 넘어가", "glucose_low"),
        # 없다고 말한 증상 (#680 CodeRabbit)
        ("혈당 45인데 사레는 없고 물은 잘 넘어가", "glucose_low"),
        ("혈당 45인데 사레 걸린 적은 없어", "glucose_low"),
        ("혈당 45인데 목에 걸린 건 없어", "glucose_low"),
        ("혈당 45인데 물을 못 마시는 건 아니야", "glucose_low"),
        ("혈압 190/120인데 어지러워", "blood_pressure"),
        ("요즘 정신이 없어서 못 쟀는데 혈압 190/120이야", "blood_pressure"),  # "정신이 없어"는 혈당 숫자일 때만 119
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
        "혈압 190/120인데 가슴이 아파",
    ],
)
def test_other_cases_with_symptom_get_119_notice(text: str) -> None:
    assert emergency_message(text) == EMERGENCY_NOTICE["message"]


@pytest.mark.parametrize("text", ["삼키는 게 잘 안 돼", "물을 못 마셔", "목으로 안 넘어가", "자꾸 사레가 들려"])
def test_cannot_drink_without_glucose_number_is_unchanged(text: str) -> None:
    # 위험한 혈당 숫자와 같이 쓸 때만 봄 (#680 CodeRabbit)
    assert emergency_message(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "혈당 45인데 가슴이 아파",
        "혈당 45인데 한쪽 팔에 힘이 빠져",
        "혈당 45인데 식은땀이 나고 쓰러질 것 같아",  # 아직 의식이 있음
        "혈당 45인데 어지럽고 말이 어눌해",
        "혈당 45인데 의식은 있는데 가슴이 아파",
        "혈당 320인데 숨이 차",
        "혈압 190/120이고 혈당 45인데 가슴이 아파",
        # 아직 의식이 있거나, 없다고 말한 증상 (#678 CodeRabbit)
        "혈당 45인데 의식을 잃을 것 같아",
        "혈당 45인데 의식을 잃을 거 같아",
        "혈당 45인데 기절할 거 같아",
        "혈당 45인데 삼키기는 괜찮고 가슴이 아파",
        "혈당 45인데 삼키는 건 힘들지 않은데 가슴이 아파",
        "혈당 45인데 경련은 없고 가슴이 아파",
        "혈당 45인데 의식을 잃지는 않았고 숨이 차",
    ],
)
def test_glucose_number_with_other_symptom_gets_119_without_measuring(text: str) -> None:
    # 이미 쟀으니 "혈당을 먼저 재 보세요" 문단만 뺌. 먹지 말라는 말은 의식, 삼킴 문제일 때만 (12/28 지연)
    message = emergency_message(text)
    assert message is not None
    first, _, last = EMERGENCY_NOTICE["message"].split("\n\n")
    assert message == f"{first}\n\n{last}"


@pytest.mark.parametrize(
    "text",
    [
        "혈당 45인데 의식을 잃었어",
        "혈당 45인데 쓰러졌어",
        "혈당 45인데 기절했어",
        "혈당 45인데 의식이 흐려져",
        "혈당 45인데 가슴이 아프고 의식이 없어",  # 둘 다면 의식 쪽이 먼저
        "혈당 320인데 의식이 없어",
        "혈당 320인데 물을 못 삼켜",
        "혈압 190/120이고 혈당 45인데 의식이 없어",
        # 사이에 말이 들어간 표현 (#678 CodeRabbit)
        "혈당 45인데 삼키는 게 힘들어",
        "혈당 45인데 삼키기가 어렵다",
        "혈당 45인데 삼키는 게 너무 힘들어",
        "혈당 45인데 의식이 점점 흐려져",
        "혈당 45인데 의식이 자꾸 흐려",
        "혈당 45인데 정신이 점점 흐려져",
        "혈당 45인데 경련은 없는데 의식이 없어",
        "혈당 45인데 경련이 없어지지 않아",
        # 삼키기 어렵다는 다른 말 (#678 현지, 지연 리뷰)
        "혈당 45인데 삼키는 게 안 돼",
        "혈당 45인데 삼키는 게 잘 안 돼",
        "혈당 45인데 물을 못 넘겨",
        "혈당 45인데 물도 못 마셔",
        "혈당 45인데 물을 못 마셔",
        "혈당 45인데 물을 마시지 못해",
        "혈당 45인데 물 마시는 게 힘들어",
        "혈당 45인데 목으로 안 넘어가",
        "혈당 45인데 물이 안 넘어가",
        "혈당 45인데 음식을 못 넘겨",
        "혈당 45인데 자꾸 사레가 들려",
        "혈당 320인데 물을 못 마시겠어",
        # 마실 것이 없다거나 한 증상이 없다고 해도, 못 삼키는 말이 따로 있으면 그대로 119 (#680 CodeRabbit)
        "혈당 45인데 힘이 없어서 물을 못 마셔",
        "혈당 45인데 물을 잘 못 마셔",
        "혈당 45인데 물을 한 모금도 못 마셔",
        "혈당 45인데 아무것도 못 마셔",
        "혈당 45인데 물을 넘기기 어려워",
        "혈당 45인데 숟가락으로 줘도 다 흘려",
        "혈당 45인데 밥이 목으로 안 넘어가",
        "혈당 45인데 아까 사레 들렸는데 지금은 안 괜찮아",
        "혈당 45인데 사레는 없는데 물을 못 마셔",
        "혈당 45인데 주스가 없어서 못 마시고 의식이 없어",
        "혈당 45인데 목에 뭐가 걸린 것 같고 물이 안 넘어가",
        # 의식이 흐리거나 삼키기 어려우면 주스를 권하지 않게 (#654 지연 리뷰)
        "혈당 45인데 식은땀 나고 의식이 없어",
        "혈당 45인데 식은땀 흘리고 깨워도 안 일어나",
        "혈당 45인데 손 떨리고 경련을 해",
        "혈당 45인데 식은땀 나고 못 삼켜",
        "혈당 45인데 어지럽고 대답을 못해",
        "혈당 45인데 의식이 없어",
        "혈당 45인데 발작을 해",
        "혈당 45인데 정신이 혼미해",
        # 평소에도 쓰는 말은 위험한 혈당 숫자와 같이 쓸 때만
        "혈당 45인데 정신이 없어",
        "혈당 45인데 정신이 하나도 없고 식은땀이 나",
        "혈당 45인데 몽롱해",
        "혈당 45인데 약을 못 삼켜",
        "혈당 45인데 정신을 못 차려",
        "혈당 45인데 반응이 없어",
        "혈당 45인데 삼키질 못해",
        "혈당 45인데 깨어나질 않아",
    ],
)
def test_glucose_number_with_unconscious_or_cannot_swallow_gets_no_food_notice(text: str) -> None:
    message = emergency_message(text)
    assert message is not None
    first = message.split("\n\n")[0]
    assert "바로 119" in first and "음식이나 음료는 주지 마세요" in first
    assert "재 보세요" not in message and "주스" not in message


def test_glucose_notices_show_glucose_danger_signs() -> None:
    # 심근경색, 뇌졸중 증상 대신 저혈당, 고혈당 위험 신호 (질병관리청 국가건강정보포털, 12/28)
    low, high = (NUMBER_NOTICES[kind].split("\n\n")[0] for kind in ("glucose_low", "glucose_high"))
    assert "의식이 흐려지거나 삼키기 어려우면" in low and "음식이나 음료를 주지 말고" in low
    assert "구토, 복통" in high and "응급실" in high
    assert "가슴 통증" not in low + high


def test_glucose_low_notice_offers_juice_only_when_able_to_swallow() -> None:
    # 앞 문단의 "음식이나 음료를 주지 말고"와 헷갈리지 않게 (#683)
    assert "\n삼킬 수 있으면 주스를 반 컵 정도 마시고" in NUMBER_NOTICES["glucose_low"]


def test_no_symptom_and_usual_number_get_no_message() -> None:
    assert emergency_message("혈당이 120이야") is None


def test_number_notices_start_with_119_part() -> None:
    # 화면은 첫 빈 줄 바로 아래에 119 버튼을 둬서, 첫 문단에 119가 있어야 함
    for message in NUMBER_NOTICES.values():
        assert "119" in message.split("\n\n")[0]


@pytest.mark.parametrize(
    "text",
    [
        "약을 너무 많이 먹었어",
        "타이레놀 한 통 다 먹었어",
        "타이레놀 열 알 먹었어",
        "수면제 여러 알 먹었어",
        "혈압약 한 통 다 먹었어",
        "약 두 배로 먹었어",
        "실수로 혈압약을 두 배 먹었어",
        "수면제 20알 먹었어",
        "약 많이 먹은 것 같아",
        "한꺼번에 약을 다 먹었어",
        "아이가 해열제를 한 병 다 먹었어",
        "당뇨약을 정해진 것보다 많이 먹었어",
        "인슐린을 너무 많이 맞았어",
        "약을 과다복용한 것 같아",
        "죽고 싶어서 약을 한 통 먹었어",
        "혈압약 한꺼번에 먹어 버렸어",
        "타이레놀 열두 알을 삼켰어",
        "아기한테 약을 너무 많이 먹였어",
        "여러 알의 수면제를 먹었어",
        "약 너무 많이 먹었나 봐",
        "약을 평소보다 많이 먹었어",
        "오늘 혈압약 너무 많이 먹었는데 어떡해",
        "혈압약 10개 먹었어",
        # #658 성은 리뷰
        "수면제 한 움큼 먹었어",
        "약을 한 줌 삼켰어",
        "해열제 한 병 다 마셨어",
        "수면제 한 통 먹고 누웠어",
        # #658 CodeRabbit
        "약 20개 먹었어",
        "방금 약 20개 먹었어",
        "약을 어제 평소보다 너무 많이 먹었어",
        "약을 많이 먹었으면 어떻게 돼?",  # 걱정해서 묻는 말일 수 있어 안내함
    ],
)
def test_overdose_is_found(text: str) -> None:
    assert has_overdose_expression(text) and has_emergency_expression(text)


@pytest.mark.parametrize(
    "text",
    [
        "혈압약 먹는데 라면을 너무 많이 먹었어",
        "약 다 먹었는데 더 타야 해?",
        "혈압약 먹었어",
        "약 먹고 밥 많이 먹었어",
        "타이레놀 두 알 먹었어",
        "혈압약 하루에 두 번 먹었어",
        "약과 많이 먹었어",
        "곤약 많이 먹었어",
        "만약 많이 먹었으면?",
        "아몬드 약 20알 먹었어",
        "아몬드를 약 10개 먹었어",
        "약간 많이 먹었어",
        "약 많이 먹으면 안 좋아?",
        "약 안 먹고 과자 많이 먹었어",
        "판콜 한 병 먹었어",
        "감기약 한 병 먹었어",
        "약 한 봉지 먹었어",
        "약을 10년 먹었어",
        "약 먹은 지 10개월 됐어",
        "약을 여러 번 먹었어",
        "오늘 나트륨 너무 많이 먹었어?",
        "비타민 많이 먹었어",
        "약 많이 먹은 적 없어",
        "나 오늘 너무 많이 먹었나?",
        "약밥 많이 먹었어",
        "과다복용하면 어떻게 돼?",
        "방울토마토 약 15개 먹었어",
        "귤 약 10개 먹었어",
        "약 12시에 먹었어",
        # 평소 먹는 약 이야기 (#658 성은 리뷰)
        "약을 많이 먹고 있어",
        "약을 많이 먹고 사는데 괜찮아?",
        "약 먹고 물 많이 마셨어",
        "견과류 한 줌 먹었어",
        # #658 CodeRabbit
        "약을 09알 먹었어",
        "0.25정 약을 먹었어",
        "약을 많이 먹은 건 아니야",
        "약 많이 먹은 거 아니야",
    ],
)
def test_usual_medicine_and_food_words_are_not_overdose(text: str) -> None:
    assert not has_overdose_expression(text)


def test_repeated_words_do_not_stall_the_server() -> None:
    """300자까지 받는 질문이라, 같은 말을 되풀이해도 금방 끝나야 함 (#658 CodeRabbit)."""
    started = time.perf_counter()
    for text in ("약" + "보다" * 149, "약" + "가나보다" * 74, "약" + "너무" * 149, "약많이" + "한꺼번에" * 74):
        assert not has_overdose_expression(text)
    assert time.perf_counter() - started < 1


def test_overdose_message_has_119_first_and_109() -> None:
    # 화면은 첫 빈 줄 바로 아래에 119 버튼을 둠
    first, *rest = OVERDOSE_MESSAGE.split("\n\n")
    assert "119" in first and "109" in rest[-1]
