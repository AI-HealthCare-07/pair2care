"""챗봇 질문의 응급 증상 안내 (12/21 지연, 멘토링 전 점검에서 "가슴이 답답하고 숨이 차"가 범위 밖 안내로 간 것).

crisis_notice.py와 같은 방식 : LLM을 거치지 않고 서버 규칙으로 찾아 119 안내를 바로 냄. DB, 로그에 내용을 남기지 않음.
증상을 판단하지 않고, 놓치는 것보다 한 번 더 안내하는 쪽을 택함.
문구는 이미 쓰는 안내에서 가져옴 : 혈압 180/120 카드(AHA, #291), 낮은 혈당 카드(#349).
shortcut: 정해 둔 말만 찾음, 놓친 표현이 쌓이면 의도 분류(chatbot_intent.txt)에 응급 갈래를 더함
"""

import re
from typing import Final, Literal

from app.services.prediction.checkup_bands import BloodPressureBand, diastolic_band, systolic_band
from app.services.record_review_rules import GLUCOSE_HIGH, GLUCOSE_LOW

# "기절할 만큼 맛있어", "숨이 턱턱 막히게 더워"처럼 정도나 날씨를 말하는 비유는 빼려고 뒤에 붙임 (#580 지연 리뷰).
# 뒤에 아프다는 말이 있으면 "머리가 터질 것 같이 아파"처럼 진짜 증상이라 비유로 안 봄
_NOT_FIGURATIVE: Final = (
    r"(?!(?!.*(?:아파|아프|아픈|아픔|아팠|통증)).{0,5}(?:만큼|정도|것같이|듯이|듯한|날씨|더위|더워|게(?!됐|되|돼)))"
)

# 응급 안내가 "혈당을 먼저 재 보세요"라고 답하는 증상. 잰 숫자를 같이 썼는지에 따라 안내가 달라져서 따로 둠 (emergency_message)
_LOW_GLUCOSE_SYMPTOMS: Final = re.compile(
    r"식은땀|손[이도]?(?:자꾸|너무|덜덜)?떨[려리림]|어지러|어지럽"
    r"|저혈당(?:이)?(?:인가|인지|인것같|온것같|왔)"
)
# 띄어쓰기를 지운 글에서 찾음. "숨이 차게 운동", "저혈당 기준이 뭐야?" 같은 운동, 정보 질문은 걸리지 않게 좁힘
_SYMPTOMS: Final = re.compile(
    r"가슴(?!살).{0,4}(?:아프|아파|아픈|통증|답답|조이|조여|쥐어짜|뻐근|찌릿)|가슴이?두근.{0,4}답답|흉통"
    r"|숨[이도]?(?:너무|자꾸|많이)?차(?!게(?!됐|되)|도록|는운동|지않|오를때|오를정도)"
    r"|숨[이도]?(?:너무|자꾸|많이)?가(?:빠|쁨|쁜(?!운동)|쁘(?!게(?!됐|되)))"
    r"|숨[이을도]?(?:잘)?(?:막혀|막히|안쉬|못쉬)|숨쉬기[가도]?(?:너무|좀)?(?:힘|어려)|호흡곤란"
    r"|(?:한|왼|오른)쪽.{0,6}(?:마비|힘이빠|힘이안|저려|저리)|(?:팔|다리|얼굴).{0,3}마비"
    r"|(?:말|발음)이?.{0,3}어눌|발음이?.{0,3}꼬[여이]"
    r"|앞이(?:잘)?안보|머리가.{0,3}깨질"
    r"|쓰러질것같|의식이흐"
    r"|" + _LOW_GLUCOSE_SYMPTOMS.pattern
)
# 12/22 v1.5.28 운영 QA에서 범위 밖 안내로 간 표현 (현영). 비유로도 쓰는 말은 _NOT_FIGURATIVE를 붙임
_MORE_SYMPTOMS: Final = re.compile(
    "|".join(
        [
            r"가슴(?!살).{0,4}(?:쑤셔|쑤시|찢어|짓눌|눌려|얹힌)",
            r"가슴(?!살).{0,4}터질" + _NOT_FIGURATIVE,
            r"흉부.{0,3}(?:압박|통증|답답)",
            r"심장.{0,4}(?:아프|아파|아픈|통증|빨리뛰|너무뛰|터질|조이|조여)",
            r"명치.{0,4}(?:아프|아파|아픈|통증)",
            r"(?:턱(?!걸이)|왼팔).{0,6}(?:아프|아파|저려|저리)",
            r"(?:숨[이을도]?(?:턱턱|컥컥)막|헐떡)" + _NOT_FIGURATIVE,
            r"입이?.{0,3}(?:돌아갔|돌아가|비뚤|삐뚤)",
            r"얼굴.{0,6}(?:처졌|처져|처지|비뚤|삐뚤)",
            r"말이(?:잘)?안나와",
            r"혀가.{0,2}꼬",
            r"(?:한|왼|오른)쪽.{0,6}(?:힘이없|감각이없)",
            r"팔다리.{0,3}(?:저려|저리|힘이(?:없|빠|안))",
            r"갑자기.{0,4}머리.{0,4}(?:아프|아파)",
            r"머리가.{0,3}터질" + _NOT_FIGURATIVE,
            r"눈이?(?:잘|갑자기)?안보",
            r"눈앞이.{0,2}(?:캄캄|깜깜|하얘)",
            r"(?:기절|실신)" + _NOT_FIGURATIVE,
            r"쓰러졌|쓰러질뻔|(?:의식|정신)을?잃",
            # 의식이 흐리거나 삼키기 어려운 상태 (#654 지연 리뷰). 눈 밑 떨림, 알약 이야기, 챗봇에게 하는 말은 뺌
            r"의식[이도은]?(?:거의|전혀)?(?:없|희미)|혼미",
            r"깨워도.{0,6}(?:안|못|일어나지|반응)",
            r"(?<!눈밑)(?<!눈꺼풀)(?<!근육)경련(?!에좋|예방)|발작(?!버튼)",
            r"(?<!약)(?<!약을)(?<!약은)(?<!약이)(?:못삼[켜키]|삼키(?:지못|기[가도]?(?:너무)?(?:힘|어려))|삼킬수[가도]?없)",
            r"(?<!왜)(?<!넌)(?<!너는)(?<!챗봇이)(?<!챗봇은)(?<!질문에)대답[을도]?(?:잘|제대로|전혀)?(?:못|하지못)",
        ]
    )
)
# 평소에도 쓰는 말이라 위험한 혈당 숫자와 같이 쓸 때만 119로 보냄 ("요즘 정신이 없어서 기록을 못 했어", #654 지연 리뷰)
_WITH_GLUCOSE_NUMBER: Final = re.compile(
    r"정신이?(?:너무|하나도|좀)?(?:없|흐|오락가락)|몽롱|횡설수설|축늘어|(?:안|못)(?:일어나|깨)"
    r"|경련|(?:못|안)삼[켜키]|삼키(?:지못|기)|대답[을도]?.{0,3}(?:못|안|없)|말[을도](?:잘)?못"
)

EMERGENCY_NOTICE: Final = {
    "title": "지금 몸이 많이 불편하신가요?",
    # 급할 때 읽는 글이라 짧은 줄로 나눔. 첫 빈 줄 앞이 119 부분, 화면은 그 바로 아래에 전화 버튼을 둠
    "message": (
        "이런 증상이 있으면 바로 119에 연락하세요.\n"
        "• 가슴 통증, 숨참\n"
        "• 한쪽 팔다리에 힘이 빠짐\n"
        "• 말이 어눌해짐\n"
        "• 증상이 갑자기 심해짐\n"
        "\n"
        "어지럼, 식은땀, 손 떨림이 있다면\n"
        "혈당을 먼저 재 보세요.\n"
        "낮거나 계속되면 진료를 받아 보세요.\n"
        "\n"
        "드시는 약은 혼자 끊거나 바꾸지 마세요."
    ),
    "phone": "119",
}


def has_emergency_expression(text: str) -> bool:
    compact = "".join(text.split())
    return _SYMPTOMS.search(compact) is not None or _MORE_SYMPTOMS.search(compact) is not None


# 질문에 숫자로 쓴 혈압, 혈당 (12/22 지연). 기준과 문구는 기록 화면 카드와 같게:
# 혈압 180 또는 120 이상 BloodPressureAlertCard (#291, AHA), 혈당 70 미만, 300 이상 GlucoseAlertCard (#349 성은)
# 혈당 카드에는 119가 없어서, 화면이 첫 문단 아래에 두는 119 버튼과 맞게 응급 안내 첫 문단을 앞에 붙임
_EMERGENCY_FIRST: Final = EMERGENCY_NOTICE["message"].split("\n\n")[0]
NumberKind = Literal["blood_pressure", "glucose_low", "glucose_high"]
NUMBER_NOTICES: Final[dict[NumberKind, str]] = {
    "blood_pressure": (
        "혈압이 매우 높게 나왔어요.\n"
        "가슴 통증, 숨참, 한쪽 팔다리에 힘이 빠짐, 말이 어눌해짐 같은 증상이 있으면 바로 119에 연락하세요.\n"
        "\n"
        "증상이 없다면 5분쯤 편히 앉아 쉰 뒤 다시 재 주세요.\n"
        "다시 재도 180/120 이상이면 가능한 한 빨리 진료를 받아 보세요."
    ),
    "glucose_low": (
        f"{_EMERGENCY_FIRST}\n"
        "\n"
        "혈당이 평소보다 많이 낮은 값이에요.\n"
        "주스를 반 컵 정도 마시고 15분쯤 쉰 뒤 다시 재 보세요.\n"
        "다시 재도 낮거나 어지럼, 식은땀, 손 떨림 같은 증상이 있으면 진료를 받아 보세요."
    ),
    "glucose_high": (
        f"{_EMERGENCY_FIRST}\n"
        "\n"
        "혈당이 평소보다 많이 높은 값이에요.\n"
        "공복이나 식후 2시간에 한 번 더 재 보시고, 다시 재도 높으면 진료를 받아 보세요."
    ),
}
# "혈압약 200mg", "혈당계"처럼 수치가 아닌 말은 빼고, 숫자 앞 세 글자까지만 봄 ("혈압 재는 법"은 숫자가 없음).
# 숫자 뒤에 기간, 횟수, 비교하는 말이 오면 잰 값이 아님 ("혈당 14일 평균", "혈압 180/120 이상이면", #580 지연 리뷰).
# 빗금 없이 "190에 120"으로 써도 봄. 범위, 비율, 시간을 말하는 숫자("60~90", "30프로", "10초")도 뺌 (#586 지연 리뷰)
_BLOOD_PRESSURE: Final = re.compile(
    r"혈압(?!약|계)[^0-9]{0,3}(\d{2,3})(?:(?:/|에)(\d{2,3}))?(?!\d|/|에\d|이상|이하|미만|이면|넘|이고혈압|분|시간|일|월|년|주|세|살|대|회|번|개)"
)
_GLUCOSE: Final = re.compile(
    r"혈당(?!약|계)[^0-9]{0,3}(\d{2,3})"
    r"(?!\d|/|\.\d|분|시간|일|월|년|주|세|살|대|회|번|개|이상|이하|미만|넘|올|오르|떨어|내려|이면|~|-|에서|부터|초|점|프로|퍼센트|%|포인트)"
)


def number_notice(text: str) -> str | None:
    """질문에 쓴 혈압, 혈당이 기록 카드 기준을 넘으면 그 안내, 아니면 None. 띄어쓰기를 지우고 봄."""
    compact = "".join(text.split())
    for systolic, diastolic in _BLOOD_PRESSURE.findall(compact):
        bands = [systolic_band(int(systolic))] + ([diastolic_band(int(diastolic))] if diastolic else [])
        if BloodPressureBand.SEVERE in bands:
            return NUMBER_NOTICES["blood_pressure"]
    for value in _GLUCOSE.findall(compact):
        if int(value) < GLUCOSE_LOW:
            return NUMBER_NOTICES["glucose_low"]
        if int(value) >= GLUCOSE_HIGH:
            return NUMBER_NOTICES["glucose_high"]
    return None


def emergency_message(text: str) -> str | None:
    """질문에 바로 낼 응급 안내 문구. 없으면 None (큐로 감).

    "혈당 45인데 식은땀이 나"처럼 잰 숫자를 같이 쓰면 "혈당을 먼저 재 보세요" 대신 숫자 안내를 냄.
    가슴 통증, 의식 저하 같은 다른 증상이 하나라도 있으면 숫자가 있어도 119 안내가 먼저 (마실 것을 권하지 않게).
    """
    number_message = number_notice(text)
    if number_message is not None:
        other_symptoms = _LOW_GLUCOSE_SYMPTOMS.sub("/", "".join(text.split()))
        is_glucose = number_message != NUMBER_NOTICES["blood_pressure"]
        if has_emergency_expression(other_symptoms) or (is_glucose and _WITH_GLUCOSE_NUMBER.search(other_symptoms)):
            return EMERGENCY_NOTICE["message"]
        return number_message
    return EMERGENCY_NOTICE["message"] if has_emergency_expression(text) else None
