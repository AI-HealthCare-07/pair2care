from collections.abc import Iterable
from datetime import date

from tortoise import BaseDBAsyncClient
from tortoise.expressions import F

from app.models.usage_counts import UsageCount, UsageStep


class UsageCountRepository:
    async def add_one(self, user_id: int, step: UsageStep, used_on: date, using_db: BaseDBAsyncClient) -> None:
        """users 행을 잠근 뒤에 부를 것 (같은 날 첫 기록이 동시에 두 번 들어가지 않게)."""
        row, _ = await UsageCount.get_or_create(user_id=user_id, step=step, used_on=used_on, using_db=using_db)
        await UsageCount.filter(id=row.id).using_db(using_db).update(use_count=F("use_count") + 1)

    async def list_since(self, since: date, user_ids: Iterable[int]) -> list[tuple[UsageStep, int, date, int]]:
        rows = UsageCount.filter(used_on__gte=since, user_id__in=list(user_ids))
        return await rows.values_list("step", "user_id", "used_on", "use_count")

    async def delete_of(self, user_id: int, using_db: BaseDBAsyncClient) -> None:
        await UsageCount.filter(user_id=user_id).using_db(using_db).delete()

    async def delete_before(self, day: date) -> int:
        return await UsageCount.filter(used_on__lt=day).delete()
