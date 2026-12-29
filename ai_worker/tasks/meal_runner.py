"""식단 분류 작업(MEAL_CLASSIFY, api.md 10-2): meals 상태를 바꾸고 사진을 읽어 분류함.

torch를 import하지 않음 → 서버(app) 그룹만 깔린 CI에서도 이 모듈과 워커 테스트가 돎.
실제 분류기(meal_classify, torch)는 첫 식단 작업 때 get_classifier()가 한 번 불러 둠.
사진 읽기(read_image)와 분류기는 모듈 변수라 테스트에서 가짜로 바꿔 끼움.
"""

import asyncio
import hashlib
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Protocol

from tortoise import Tortoise
from tortoise.expressions import F
from tortoise.transactions import in_transaction

from ai_worker.core import config
from ai_worker.core import default_logger as logger
from ai_worker.tasks.meal_candidates import MODEL_CLASS_COUNT, MODEL_VERSION, Candidate, MealImageError, MealModelError
from ai_worker.tasks.meal_food_gate import FOOD_GATE_PATH, FoodGate, load_food_gate
from app.core.db.databases import TORTOISE_ORM
from app.models.foods import Food
from app.models.meals import Meal, MealStatus
from app.services import meal_storage
from shared.tasks import KST, TaskMessage


class MealLabelError(Exception):
    """모델 라벨이 foods에 없음 (모델과 시드가 어긋남). 다시 해도 같아서 재시도하지 않음"""


# 한 번 시도(사진 읽기 + 분류)의 제한 시간. 사진 읽기 connect 5초 + read 30초에 분류 여유를 더함.
# 3번 합쳐도(약 183초) 다른 워커가 가져가는 5분보다 짧음 (api.md 10-2, 12/9 이지희와 합의)
MEAL_TASK_TIMEOUT_SEC = 60

# 다시 해도 같은 실패 → 재시도 없이 바로 FAILED (api.md 10-2). 그 밖의 오류는 run_with_retry가 3번까지
UNRETRYABLE_ERRORS: tuple[type[Exception], ...] = (
    FileNotFoundError,
    MealImageError,
    MealLabelError,
    MealModelError,
)


class MealClassifier(Protocol):
    labels: list[str]
    feature_count: int
    food_gate: FoodGate | None

    def classify(self, image_bytes: bytes) -> list[Candidate]: ...


def read_from_storage(key: str) -> bytes:
    # 10-1이 meal_storage.put으로 저장한 키 (meals.image_url). 동기 함수라 asyncio.to_thread로 부름
    # 사진이 없으면 FileNotFoundError → 재시도 없이 FAILED, 접속, 권한 오류는 그대로 올라와 재시도 (12/9 이지희와 합의)
    try:
        return meal_storage.get(key)
    except ValueError as error:
        # put이 만든 키 모양이 아님 → 다시 해도 같아서 재시도 없이 FAILED (12/9 결정)
        # 읽기에서만 바꿈: 분류 쪽 ValueError까지 넓게 잡으면 버그가 묻힘. 키는 로그에 남기지 않음
        raise MealImageError("식단 사진 키 형식이 아니에요") from error


read_image: Callable[[str], bytes] = read_from_storage

_classifier: MealClassifier | None = None


def check_label_count(classifier: MealClassifier) -> None:
    """서버 파일이 MODEL_VERSION의 체크포인트인지 라벨 수로 확인. 다르면 MealModelError (버전이 틀린 기록을 남기지 않게)"""
    if len(classifier.labels) != MODEL_CLASS_COUNT:
        raise MealModelError(
            f"체크포인트 라벨 {len(classifier.labels)}개, {MODEL_VERSION}은 {MODEL_CLASS_COUNT}개 (서버 모델 파일 확인)"
        )


def get_classifier() -> MealClassifier:
    """첫 식단 작업 때 한 번만 모델을 불러 둠 (모델 로드는 몇 초 걸리고 메모리를 크게 씀)"""
    global _classifier
    if _classifier is None:
        # torch를 쓰는 모듈이라 여기서 import함. 맨 위에 두면 torch 없는 CI에서
        # ai_worker.main을 import하는 테스트(추천 워커 등)까지 깨짐 (AGENTS.md 4장 예외, 12/9 결정)
        from ai_worker.tasks.meal_classify import load_classifier

        try:
            classifier = load_classifier(config.MEAL_MODEL_PATH, config.MEAL_BACKBONE_REVISION)
            check_label_count(classifier)
        except MealModelError:
            # _classifier는 None으로 남음 → 워커는 멈추지 않고(추천 작업은 계속) 다음 식단 작업 때 다시 불러 봄
            logger.exception("식단 모델 로드 실패, 다음 식단 작업 때 다시 시도")
            raise
        # 어떤 체크포인트가 서빙 중인지 MLflow 기록과 맞춰 볼 수 있게 남김 (캐시에 넣기 전에 → 실패하면 다음에 다시)
        digest = checkpoint_digest(config.MEAL_MODEL_PATH)
        logger.info("식단 모델 로드: %s, 체크포인트 sha256 %s", MODEL_VERSION, digest[:12])
        classifier.food_gate = load_food_gate(
            FOOD_GATE_PATH,
            backbone_revision=config.MEAL_BACKBONE_REVISION,
            checkpoint_sha256=digest,
            n_features=classifier.feature_count,
        )
        if classifier.food_gate is not None:
            logger.info("음식 판별 켬: %s", classifier.food_gate.version)
        _classifier = classifier
    return _classifier


def checkpoint_digest(path: str) -> str:
    """체크포인트 파일 SHA-256 (선형 헤드라 파일이 작아 한 번에 읽음)"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


async def _init_db() -> None:
    # 워커 프로세스에서는 Tortoise가 아직 안 켜져 있음 (추천 runner와 같은 방식)
    if Meal._meta.default_connection is None:
        await Tortoise.init(config=TORTOISE_ORM)


async def to_saved_candidates(candidates: list[Candidate]) -> list[dict[str, int | float]]:
    """모델 라벨을 foods.id로 바꿈. DB에는 food_id, score만 두고 1인분 값은 10-4 응답 때 붙임.
    음식 사진이 아닌 것 같으면(빈 목록) 그대로 빈 목록 → 10-4의 is_food_suspect"""
    labels = [candidate.model_label for candidate in candidates]
    food_ids = dict(await Food.filter(model_label__in=labels).values_list("model_label", "id"))
    unknown = [label for label in labels if label not in food_ids]
    if unknown:
        logger.warning("foods에 없는 모델 라벨: %s", ", ".join(unknown))
        raise MealLabelError(", ".join(unknown))
    return [{"food_id": food_ids[candidate.model_label], "score": candidate.score} for candidate in candidates]


async def _mark_failed(meal: Meal) -> None:
    """재시도해도 같은 실패 → 바로 FAILED, retry_count + 1 (10-6 다시 분석 횟수).
    저장처럼 아직 PROCESSING일 때만 바꿈 (그 사이 지워졌거나 다른 처리가 먼저 끝냈으면 덮지 않음)"""
    await Meal.filter(id=meal.id, status=MealStatus.PROCESSING).update(
        status=MealStatus.FAILED,
        retry_count=F("retry_count") + 1,
        updated_at=datetime.now(KST),
    )


async def meal_status(task: TaskMessage, *, mark_failed: bool = False) -> MealStatus | None:
    """발행할 상태는 DB에 저장된 값 (재시도 없는 실패도 runner는 정상으로 끝나서).

    None: 지워졌거나 다른 사용자의 식단 → 알릴 화면이 없어 발행하지 않음
    mark_failed: 3번 다 실패한 작업 → FAILED, retry_count + 1. PROCESSING일 때만 바꿈
    (그 사이 10-6으로 PENDING이 된 식단을 지난 메시지가 FAILED로 덮지 않게, 12/9 결정)
    """
    await _init_db()
    async with in_transaction(Meal._meta.default_connection) as conn:
        meal = await Meal.filter(id=task.target_id, user_id=task.user_id).using_db(conn).select_for_update().first()
        if meal is None:
            return None
        if mark_failed and meal.status == MealStatus.PROCESSING:
            meal.status = MealStatus.FAILED
            meal.retry_count += 1
            meal.updated_at = datetime.now(KST)
            await meal.save(using_db=conn, update_fields=["status", "retry_count", "updated_at"])
        return meal.status


async def run_meal_classify(task: TaskMessage) -> None:
    await _init_db()
    # 분류(몇 초) 동안 10-4 조회가 PROCESSING을 보게 사진을 읽기 전에 먼저 바꿈.
    # PENDING, PROCESSING(워커가 죽은 뒤 다시 배달)인 이 사용자의 식단만. 지워졌거나 다른 사용자의 식단,
    # 이미 끝난 식단은 건드리지 않고 끝냄 → finish_message가 지금 상태를 보고 발행할지 정함 (api.md 10-2)
    is_claimed = await Meal.filter(
        id=task.target_id,
        user_id=task.user_id,
        status__in=[MealStatus.PENDING, MealStatus.PROCESSING],
    ).update(status=MealStatus.PROCESSING, updated_at=datetime.now(KST))
    if not is_claimed:
        return
    meal = await Meal.get(id=task.target_id)
    try:
        classifier = get_classifier()  # 첫 작업 때 몇 초 걸리는 모델 로드는 제한 시간 밖에서
        # 넘으면 TimeoutError → 재시도 없는 오류가 아니라서 run_with_retry가 다시 시도함
        async with asyncio.timeout(MEAL_TASK_TIMEOUT_SEC):
            image_bytes = await asyncio.to_thread(read_image, meal.image_url)
            candidates = await asyncio.to_thread(classifier.classify, image_bytes)
        saved_candidates = await to_saved_candidates(candidates)
    except UNRETRYABLE_ERRORS as error:
        # 로그에는 작업 id와 오류 종류만 (사진 키, 사용자 정보는 남기지 않음)
        logger.warning("재시도 없이 식단 분류 실패: %s %s", task.task_id, type(error).__name__)
        await _mark_failed(meal)
        return
    # 아직 PROCESSING일 때만 저장 (조건부 UPDATE라 행을 잠그고 확인한 뒤 바꿈). 분류 사이에 지워졌거나(10-7)
    # 다른 처리가 먼저 끝냈으면 0건이라 덮지 않음 → finish_message가 지금 상태를 보고 발행할지 정함
    await Meal.filter(id=meal.id, status=MealStatus.PROCESSING).update(
        candidates=saved_candidates,
        model_version=MODEL_VERSION,
        status=MealStatus.COMPLETED,
        updated_at=datetime.now(KST),
    )
