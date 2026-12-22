"""10장 식단 사진 올리기(10-1)·상세·음식 고르기(10-4·10-5)용 식단 저장소."""

from datetime import datetime
from typing import Any, Final
from uuid import UUID

from tortoise.transactions import in_transaction

from app.core import config
from app.models.meals import Meal, MealCategory, MealStatus
from app.models.users import User

# 음식을 고를 수 있는 상태 (PENDING·PROCESSING은 워커가 쓰는 중이라 409)
SELECTABLE_STATUSES: Final = (MealStatus.COMPLETED, MealStatus.FAILED)


class MealCommitUncertainError(Exception):
    """행을 넣은 뒤(커밋하거나 연결을 돌려줄 때) 오류가 나서 커밋됐는지 알 수 없음. meal_id는 넣었던 행."""

    def __init__(self, meal_id: int) -> None:
        super().__init__(f"식단 커밋 결과를 알 수 없음: meal_id={meal_id}")
        self.meal_id = meal_id


class MealRepository:
    def __init__(self) -> None:
        self._model = Meal

    async def get_owned(self, meal_id: int, user_id: int) -> Meal | None:
        """내 식단만. 없거나 남의 id면 None → 404."""
        return await self._model.get_or_none(id=meal_id, user_id=user_id)

    async def delete_owned(self, meal_id: int, user_id: int) -> bool:
        """10-7 내 식단 지우기. 라벨(meal_labels)은 DB가 같이 지움. 지운 행이 없으면 False."""
        return await self._model.filter(id=meal_id, user_id=user_id).delete() > 0

    async def list_on_day(self, user_id: int, start: datetime, end: datetime) -> list[Meal]:
        """10-3 [start, end)에 먹은 내 식단 전부 (분석 중·실패·고르기 전 포함). (eaten_at, id) 오름차순.

        list_chosen_on_day와 같은 기간·정렬에서 '음식을 고른 식단만' 조건만 뺌 (그쪽은 10-9 누적용이라 그대로 둠)
        """
        return await self._model.filter(user_id=user_id, eaten_at__gte=start, eaten_at__lt=end).order_by(
            "eaten_at", "id"
        )

    async def list_chosen_on_day(self, user_id: int, start: datetime, end: datetime) -> list[Meal]:
        """[start, end)에 먹은, 음식을 고른 식단 (10-9 누적용). (eaten_at, id) 오름차순."""
        return await self._model.filter(
            user_id=user_id, food_id__isnull=False, eaten_at__gte=start, eaten_at__lt=end
        ).order_by("eaten_at", "id")

    async def update_if_selectable(self, meal_id: int, user_id: int, changes: dict[str, Any]) -> bool:
        """COMPLETED·FAILED일 때만 바꿈 (워커·재분류와 경쟁 방지). 바뀐 행이 없으면 False.

        QuerySet.update()는 auto_now가 돌지 않아 updated_at을 직접 넣음.
        """
        updated_count = await self._model.filter(id=meal_id, user_id=user_id, status__in=SELECTABLE_STATUSES).update(
            **changes, updated_at=datetime.now(config.TIMEZONE)
        )
        return updated_count > 0

    async def create_pending(self, user_id: int, image_key: str, eaten_at: datetime, task_id: UUID) -> Meal | None:
        """10-1 PENDING 식단을 만들고 커밋. 탈퇴했거나 없는 사용자면 만들지 않고 None.

        users 행을 먼저 잠가서(SELECT … FOR UPDATE) 탈퇴(2-8)와 한 줄로 섬 (api.md 2-8·10-1, 잠금 순서 users → meals).
        이 함수가 끝나면 커밋된 상태 → 부르는 쪽은 그 뒤에 XADD (커밋 전에 넣으면 워커가 행을 못 봄)

        오류가 난 단계에 따라 나눔 (부르는 쪽이 사진을 지워도 되는지 판단):
        - 행을 넣기 전 오류 → 커밋을 보내지 않았으니 롤백 확실 → 원래 예외 그대로
        - 행을 넣은 뒤 오류 → 트랜잭션을 끝낼 때(커밋, 연결 반환) 난 것이라 커밋됐는지 알 수 없음 → MealCommitUncertainError
        """
        created: Meal | None = None
        try:
            async with in_transaction(self._model._meta.default_connection) as conn:
                user = await User.filter(id=user_id).using_db(conn).select_for_update().first()
                if user is None or not user.is_active:
                    return None
                created = await self._model.create(
                    using_db=conn,
                    user_id=user_id,
                    image_url=image_key,
                    eaten_at=eaten_at,
                    category=MealCategory.MEAL,
                    status=MealStatus.PENDING,
                    task_id=task_id,
                )
        except Exception as error:
            if created is not None:
                raise MealCommitUncertainError(created.id) from error
            raise
        return created

    async def find_with_task(self, meal_id: int, user_id: int, task_id: UUID) -> Meal | None:
        """커밋 결과가 불확실할 때 다시 읽기. 이 요청이 넣은 행(meal_id·user_id·task_id가 모두 같음)만."""
        return await self._model.get_or_none(id=meal_id, user_id=user_id, task_id=task_id)

    async def mark_queue_failed(self, meal_id: int, user_id: int, task_id: UUID) -> bool:
        """10-1 큐 등록 실패 : 이 요청의 작업이 아직 PENDING일 때만 FAILED, task_id는 비움 (retry_count 그대로).

        워커가 먼저 가져갔거나(PROCESSING 등), 지워졌거나, 다른 작업으로 바뀌었으면 0행 → False (덮지 않음)
        """
        updated_count = await self._model.filter(
            id=meal_id, user_id=user_id, status=MealStatus.PENDING, task_id=task_id
        ).update(status=MealStatus.FAILED, task_id=None, updated_at=datetime.now(config.TIMEZONE))
        return updated_count > 0
