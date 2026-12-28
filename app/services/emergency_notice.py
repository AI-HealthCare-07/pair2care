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
# 의식이 흐리거나 삼키기 어려운 상태 (#654 지연 리뷰). 눈 밑 떨림, 알약 이야기, 챗봇에게 하는 말은 뺌
# "의식이 점점 흐려져", "삼키는 게 힘들어"처럼 사이에 말이 들어가도 봄 (#678 CodeRabbit)
_GRADUALLY: Final = r"(?:거의|전혀|하나도|너무|많이|좀|조금씩|조금|약간|점점|점차|서서히|자꾸|계속|갑자기)*"
_HARD_TO_SWALLOW: Final = rf"삼키(?:기|는(?:게|것|거|건|데))[가도이은는]?{_GRADUALLY}(?:힘(?!안들|들지(?:는|도)?않)|어려|어렵(?!지(?:는|도)?않))"
_UNCONSCIOUS_OR_CANNOT_SWALLOW: Final = (
    rf"의식[이도은]?{_GRADUALLY}(?:없|희미|흐[려리린림릿])|혼미",
    r"깨워도.{0,6}(?:안|못|일어나지|반응)",
    r"(?<!눈밑)(?<!눈꺼풀)(?<!근육)경련(?!에좋|예방)|발작(?!버튼)",
    rf"(?<!약)(?<!약을)(?<!약은)(?<!약이)(?:못삼[켜키]|삼키지못|{_HARD_TO_SWALLOW}|삼킬수[가도]?없)",
    r"(?<!왜)(?<!넌)(?<!너는)(?<!챗봇이)(?<!챗봇은)(?<!질문에)대답[을도]?(?:잘|제대로|전혀)?(?:못|하지못)",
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
            *_UNCONSCIOUS_OR_CANNOT_SWALLOW,
        ]
    )
)
# 평소에도 쓰는 말이라 위험한 혈당 숫자와 같이 쓸 때만 119로 보냄 ("요즘 정신이 없어서 기록을 못 했어", #654 지연 리뷰)
_WITH_GLUCOSE_NUMBER: Final = re.compile(
    rf"정신[이도]?{_GRADUALLY}(?:없|흐|오락가락)|{_HARD_TO_SWALLOW}|몽롱|횡설수설|축늘어|(?:안|못)(?:일어나|깨)"
    r"|정신을?(?:잘)?못차|반응[이도을]?(?:전혀|거의)?(?:없|안|못)|(?:깨어나|일어나)(?:지|질)(?:를)?(?:못|않|안)"
    r"|경련|(?:못|안)삼[켜키]|삼키(?:기|[지질](?:를|도)?(?:못|않|안))|대답[을도]?.{0,3}(?:못|안|없)|말[을도](?:잘)?못"
)
# 음식이나 음료를 주면 안 되는 상태. "쓰러질 것 같아", "정신을 잃을 것 같아"는 아직 의식이 있어 뺌
_NO_FOOD: Final = re.compile(
    "|".join(
        [
            *_UNCONSCIOUS_OR_CANNOT_SWALLOW,
            r"쓰러졌|(?:기절|실신)(?!할|직전|하기직전)|(?:의식|정신)을?잃(?!을(?:것|거|까|뻔|듯)|기직전)",
            _WITH_GLUCOSE_NUMBER.pattern,
        ]
    )
)
# 없다고 말한 증상은 _NO_FOOD에서 뺌 ("삼키기는 괜찮고 가슴이 아파", "경련은 없어", #678 CodeRabbit). 119가 나오는 조건은 안 바뀜
_DENIED: Final = re.compile(
    r"삼키(?:기|는(?:게|것|거|건))[가도이은는]?(?:잘|다|아직|전혀)*"
    r"(?:괜찮(?!지않)|문제[는가도]?없|되|돼|안힘|힘안들|안어려|힘들지(?:는|도)?않|어렵지(?:는|도)?않|멀쩡|편)"
    r"|(?:경련|발작)[은이도]?(?:전혀)?(?:없(?!어지)|안했|안해|하지(?:는|도)?않)"
    r"|(?:기절|실신)[은도]?(?:안했|하지(?:는|도)?않)"
    r"|(?:의식|정신)[이도은을]?(?:없|희미하|흐리|흐려지|잃)(?:지(?:는|도)?|진)않"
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


# 약을 너무 많이 먹었다는 말 (12/24 지연). 증상 안내("혈당을 재 보세요", "약을 끊지 마세요")와 할 일이 달라 문구를 따로 둠.
# 약, 양, "먹었어"가 바로 이어질 때만 봄 : "약 먹는데 라면을 너무 많이 먹었어", "약 다 먹었는데 더 타야 해?"는 안 걸림
# shortcut: 알 수로는 10알부터만 봄 (약마다 한 번에 먹는 양이 다름), "두 번 먹었어"는 하루 두 번 먹는 약과 못 가려서 뺌
_DRUG: Final = (
    r"(?:(?:혈압|당뇨|감기|두통|알)약|수면제|진통제|해열제|항생제|소화제|안정제|타이레놀|아스피린|게보린|인슐린|메트포르민"
    # "곤약", "만약", "아몬드 약 20알", "귤 약 10개"처럼 약이 아닌 말은 뺌
    r"|(?<![곤만예치절요계])(?<!땅콩)(?<!호두)(?<!아몬드)(?<!견과류)(?<!견과)(?<!토마토)(?<!포도)(?<!초콜릿)(?<!사탕)(?<!젤리)"
    r"약(?!\d+개)"
    # "약 20개 먹었어"는 맨 앞이거나 때를 말하는 말 뒤일 때만 약으로 봄 ("귤 약 10개"와 가르려고, #658 CodeRabbit)
    r"|(?:(?<![가-힣])|(?<=방금)|(?<=아까)|(?<=오늘)|(?<=어제)|(?<=지금)|(?<=실수로))약(?=\d+개))"
)
_TOO_MUCH: Final = (
    r"(?:많이|과하게|잔뜩|왕창|한꺼번에|통째로|한(?:움큼|웅큼|줌|주먹)|한번에(?:다|많이|여러알)|[두세네2-9]배"
    r"|(?:한|두|세|\d+)(?:통|판|줄|곽|박스)|(?:한|두|세|\d+)병(?=을?(?:다|전부|모두|통째로))"
    r"|(?:(?<![\d.])[1-9]\d+|열\w{0,2}|스무|서른|마흔|수십|몇십|여러)(?:알|정|캡슐|개(?!월)))"
)
_TOOK: Final = (
    r"(?:먹었|먹은(?!적|[건거것게]이?아니)|먹고(?!있|싶|사는|살|지내)|먹어버|먹여버|먹였|마셨|마신(?!적)|삼켰|삼킨|삼켜버"
    r"|복용했|복용한|털어넣었|털어넣은|맞았|맞은|놨|투여했)"
)
# "평소보다"는 한 번만 받음. 되풀이하게 두면 "보다보다보다..."에서 나눠 보는 수가 끝없이 늘어 서버가 멈춤 (#658 CodeRabbit)
_ADVERB: Final = r"(?:너무|엄청|진짜|정말|실수로|모르고|방금|아까|오늘|어제)*"
_BEFORE_AMOUNT: Final = rf"{_ADVERB}(?:[가-힣]{{2,6}}보다)?{_ADVERB}"
_AFTER_AMOUNT: Final = r"(?:을|를|이나|씩|정도|넘게|도|로|다|전부|모두|통째로|실수로|많이|한꺼번에)*"
_OVERDOSE: Final = re.compile(
    rf"{_DRUG}(?:을|를|이랑|은|는|도)?{_BEFORE_AMOUNT}{_TOO_MUCH}{_AFTER_AMOUNT}{_TOOK}"
    rf"|{_TOO_MUCH}{_AFTER_AMOUNT}(?:의)?{_DRUG}(?:을|를)?(?:다|전부|모두)?{_TOOK}"
    r"|(?:과다|과량)복용(?:을)?(?:했|한것|한거)"
)
# 근거 : 중독은 119 대상(찾기쉬운 생활법령), 약 용기 보관, 집에서 토하게 하지 않기(MSD 매뉴얼 중독 개요).
# 첫 문단 바로 아래에 119 버튼이 나옴. 일부러 먹었을 수도 있어 109를 같이 적음
OVERDOSE_MESSAGE: Final = (
    "약을 정해진 양보다 많이 먹었다면\n"
    "바로 119에 전화하세요.\n"
    "\n"
    "• 먹은 약과 양, 시간을 알려 주세요\n"
    "• 약 봉투나 통을 버리지 말고 보여 주세요\n"
    "• 억지로 토하지 말고 119에 물어보세요\n"
    "\n"
    "마음이 힘들어서 드셨다면 자살예방 상담전화 109에서도 24시간 이야기를 들어 드려요."
)


def has_overdose_expression(text: str) -> bool:
    return _OVERDOSE.search("".join(text.split())) is not None


def has_emergency_expression(text: str) -> bool:
    compact = "".join(text.split())
    return (
        _SYMPTOMS.search(compact) is not None
        or _MORE_SYMPTOMS.search(compact) is not None
        or has_overdose_expression(text)
    )


# 질문에 숫자로 쓴 혈압, 혈당 (12/22 지연). 기준과 문구는 기록 화면 카드와 같게:
# 혈압 180 또는 120 이상 BloodPressureAlertCard (#291, AHA), 혈당 70 미만, 300 이상 GlucoseAlertCard (#349 성은)
# 혈당 카드에는 119가 없어서, 화면이 첫 문단 아래에 두는 119 버튼과 맞게 119 문단을 앞에 붙임.
# 공통 응급 안내(심근경색, 뇌졸중 증상) 대신 저혈당, 고혈당 위험 신호를 씀 (질병관리청 국가건강정보포털 당뇨병 급성 합병증, 12/28)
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
        "의식이 흐려지거나 삼키기 어려우면\n"
        "음식이나 음료를 주지 말고\n"
        "바로 119에 연락하세요.\n"
        "\n"
        "혈당이 평소보다 많이 낮은 값이에요.\n"
        "주스를 반 컵 정도 마시고 15분쯤 쉰 뒤 다시 재 보세요.\n"
        "다시 재도 낮거나 어지럼, 식은땀, 손 떨림 같은 증상이 있으면 진료를 받아 보세요."
    ),
    "glucose_high": (
        "구토, 복통이 있거나\n"
        "숨이 빠르고 깊거나 의식이 흐려지면\n"
        "바로 119에 연락하거나 응급실로 가세요.\n"
        "\n"
        "혈당이 평소보다 많이 높은 값이에요.\n"
        "공복이나 식후 2시간에 한 번 더 재 보시고, 다시 재도 높으면 진료를 받아 보세요."
    ),
}
# 위험한 혈당 숫자와 의식 없음, 삼키기 어려움을 같이 쓸 때
GLUCOSE_NO_FOOD_MESSAGE: Final = (
    "바로 119에 연락하세요.\n음식이나 음료는 주지 마세요.\n\n119에 혈당 숫자와 증상을 알려 주세요."
)
# 위험한 혈당 숫자와 가슴 통증 같은 다른 증상을 같이 쓸 때 : 이미 쟀으니 "혈당을 먼저 재 보세요" 문단만 뺌 (12/28 지연)
_FIRST, _, _MEDICINE = EMERGENCY_NOTICE["message"].split("\n\n")
GLUCOSE_SYMPTOM_MESSAGE: Final = f"{_FIRST}\n\n{_MEDICINE}"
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
    return _glucose_notice(compact)


def _glucose_notice(compact: str) -> str | None:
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
    위험한 혈당 숫자가 있을 때(위험한 혈압을 같이 써도) 의식이 없거나 못 삼키면 음식이나 음료를 주지 말라고 함.
    """
    number_message = number_notice(text)
    if number_message is not None:
        compact = "".join(text.split())
        other_symptoms = _LOW_GLUCOSE_SYMPTOMS.sub("/", compact)
        is_glucose = _glucose_notice(compact) is not None
        if is_glucose and _NO_FOOD.search(_DENIED.sub("/", other_symptoms)):
            return GLUCOSE_NO_FOOD_MESSAGE
        if has_emergency_expression(other_symptoms):
            return GLUCOSE_SYMPTOM_MESSAGE if is_glucose else EMERGENCY_NOTICE["message"]
        return number_message
    return EMERGENCY_NOTICE["message"] if has_emergency_expression(text) else None
