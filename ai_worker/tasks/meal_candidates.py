"""식단 분류 결과 모양 (api.md 10-2·10-4): 후보 이름과 확률, 상위 5개 고르기, 분류 실패 종류(예외).

torch 없이 도는 부분만 모아 둠 → 서버(app) 그룹만 깔린 CI에서도 테스트되고,
워커 연결(meals.candidates 저장) 코드도 torch 없이 이 모양을 씀. 모델 계산은 meal_classify.py
"""

from dataclasses import dataclass

from ai_worker.tasks.meal_recommendation_facts import BROTH_MODEL_LABELS, NON_BROTH_MODEL_LABELS

MODEL_VERSION = "food-cls-v4"  # meals.model_version (10-2). 버전마다 차이는 docs/erd.md
# MODEL_VERSION 체크포인트의 라벨 수. 버전은 파일에 없어서, 서버 파일과 코드가 어긋나는지는 이 수로 알아봄.
# 음식을 늘리면 라벨 목록만 고치면 됨
MODEL_CLASS_COUNT = len(BROTH_MODEL_LABELS | NON_BROTH_MODEL_LABELS)
TOP_K = 5  # meals.candidates는 상위 5개 (ERD, 10-4)
SCORE_DIGITS = 3  # candidates[].score는 소수 셋째 자리 (10-4)


class MealModelError(Exception):
    """체크포인트가 없거나 모양이 맞지 않음. 다시 해도 같아서 재시도하지 않고 그 식단은 FAILED,
    워커는 멈추지 않고 다음 식단 작업 때 모델을 다시 불러 봄 (api.md 10-2)"""


class MealImageError(Exception):
    """사진을 열 수 없음(깨진 파일 등) → 다시 해도 같으니 재시도할 필요 없는 오류"""


@dataclass(frozen=True)
class Candidate:
    model_label: str  # foods.model_label (분류 음식 이름, 체크포인트 class_names)
    score: float  # softmax 확률, 소수 셋째 자리


def top_candidates(probs: list[float], labels: list[str], k: int = TOP_K) -> list[Candidate]:
    """확률이 높은 순서로 k개. 확률이 같으면 라벨 순서가 앞인 것부터 (매번 같은 결과)"""
    if len(probs) != len(labels):
        raise ValueError(f"확률 {len(probs)}개와 라벨 {len(labels)}개 수가 달라요")
    order = sorted(range(len(probs)), key=lambda i: (-probs[i], i))
    return [Candidate(labels[i], round(float(probs[i]), SCORE_DIGITS)) for i in order[:k]]
