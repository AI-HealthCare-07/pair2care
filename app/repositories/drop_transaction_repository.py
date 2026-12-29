"""물방울 원장 읽기·쓰기 (api.md 8-16, erd.md "물방울 원장 결정").

원장에 쓰는 쪽은 같은 트랜잭션에서 그 사용자의 users 행을 먼저 잠금 (api.md 8-16 "잠금 규칙").
막 만든 users 행에 넣는 가입 보상만 잠그지 않음.
"""

from datetime import date, datetime
from typing import NamedTuple

from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.functions import Sum

from app.models.challenge_checks import RewardMode
from app.models.drop_transactions import DropSource, DropTransaction

# 활성인데 그 키의 행이 없는 계정 (잠금 없는 읽기. 넣기 전에 사용자마다 잠그고 다시 확인)
MISSING_KEY_USER_IDS_SQL = """
SELECT u.`id` FROM `users` u
WHERE u.`is_active` = 1
  AND NOT EXISTS (SELECT 1 FROM `drop_transactions` d WHERE d.`user_id` = u.`id` AND d.`idempotency_key` = %s)
ORDER BY u.`id`
"""
# 공유 잠금 : 계정 삭제(FOR UPDATE)와 순서를 정하고, 체크 API(챌린지 행 잠금 → users 공유 잠금)와 교착하지 않음
LOCK_USER_SHARE_SQL = "SELECT `is_active` FROM `users` WHERE `id` = %s FOR SHARE"
# 같은 키(또는 같은 사용자·챌린지·날짜) 행이 이미 있으면 아무것도 바꾸지 않음 → 영향 행 수 1 = 새로 넣음, 0 = 이미 있음
INSERT_IGNORE_SQL = """
INSERT INTO `drop_transactions`
  (`user_id`, `source`, `amount`, `idempotency_key`, `challenge_id`, `reward_date`, `reward_mode`, `created_at`)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE `drop_transactions`.`id` = `drop_transactions`.`id`
"""
# 날짜별 이미 받은 챌린지 보상 합. source로 거르므로 가입 보상·쓰기(음수)는 한도 계산에 들어가지 않음
CHALLENGE_GRANTED_SQL = """
SELECT `reward_date`, COALESCE(SUM(`amount`), 0) AS `total` FROM `drop_transactions`
WHERE `user_id` = %s AND `source` = 'CHALLENGE' AND `reward_date` <= %s
GROUP BY `reward_date`
"""


# 확정된(완료 날짜 ≤ 기준일) 유형 있는 체크 중 아직 정산 행이 없는 것. 취소한 체크는 행이 없어 안 나옴
_UNSETTLED_CHECKS_WHERE = """
  c.`checked_on` <= %s AND c.`reward_mode` IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM `drop_transactions` d
    WHERE d.`user_id` = c.`user_id` AND d.`challenge_id` = c.`challenge_id` AND d.`reward_date` = c.`checked_on`
  )
"""
UNSETTLED_USER_IDS_SQL = f"""
SELECT DISTINCT c.`user_id` FROM `challenge_checks` c JOIN `users` u ON u.`id` = c.`user_id`
WHERE u.`is_active` = 1 AND {_UNSETTLED_CHECKS_WHERE}
ORDER BY c.`user_id`
"""
UNSETTLED_CHECKS_SQL = f"""
SELECT c.`id`, c.`challenge_id`, c.`checked_on`, c.`reward_mode` FROM `challenge_checks` c
WHERE c.`user_id` = %s AND {_UNSETTLED_CHECKS_WHERE}
ORDER BY c.`id`
"""


class UnsettledCheck(NamedTuple):
    check_id: int
    challenge_id: int
    checked_on: date
    reward_mode: RewardMode


class DropTransactionRepository:
    def __init__(self) -> None:
        self._model = DropTransaction

    async def add(self, *, user_id: int, source: DropSource, amount: int, idempotency_key: str) -> DropTransaction:
        """챌린지 칸이 없는 행 하나 (가입 보상, 쓰기). 같은 키가 이미 있으면 IntegrityError (유니크)."""
        return await self._model.create(user_id=user_id, source=source, amount=amount, idempotency_key=idempotency_key)

    async def balance_of(self, user_id: int, conn: BaseDBAsyncClient | None = None) -> int:
        """본인 원장 amount 전체 합 (받은 것 + 쓴 것(음수)). 행이 없으면 0."""
        row = (
            await self._model.filter(user_id=user_id)
            .using_db(conn)
            .annotate(total=Sum("amount"))
            .first()
            .values("total")
        )
        return int(row["total"] or 0) if row else 0

    async def list_recent(
        self, user_id: int, limit: int, conn: BaseDBAsyncClient | None = None
    ) -> list[DropTransaction]:
        """최근 것부터 (created_at 늦은 순, 같으면 id 역순). 챌린지 이름을 같이 읽음 (지워졌으면 None)."""
        return (
            await self._model.filter(user_id=user_id)
            .using_db(conn)
            .select_related("challenge", "challenge__challenge_template")
            .order_by("-created_at", "-id")
            .limit(limit)
        )

    async def list_missing_signup_user_ids(self, key: str) -> list[int]:
        rows = await self._model._meta.db.execute_query_dict(MISSING_KEY_USER_IDS_SQL, [key])
        return [int(row["id"]) for row in rows]

    async def list_unsettled_user_ids(self, final_date: date) -> list[int]:
        """정산할 체크가 있는 활성 사용자 (잠금 없는 읽기. 사용자마다 잠그고 다시 읽음)."""
        rows = await self._model._meta.db.execute_query_dict(UNSETTLED_USER_IDS_SQL, [final_date])
        return [int(row["user_id"]) for row in rows]

    async def list_unsettled_checks(
        self, user_id: int, final_date: date, conn: BaseDBAsyncClient
    ) -> list[UnsettledCheck]:
        """한 사용자의 정산할 체크, 체크 id 오름차순 (먼저 만든 체크부터 한도를 채움)."""
        rows = await conn.execute_query_dict(UNSETTLED_CHECKS_SQL, [user_id, final_date])
        return [
            UnsettledCheck(int(r["id"]), int(r["challenge_id"]), r["checked_on"], RewardMode(r["reward_mode"]))
            for r in rows
        ]

    async def challenge_granted_by_date(
        self, user_id: int, final_date: date, conn: BaseDBAsyncClient
    ) -> dict[date, int]:
        """완료 날짜별로 이미 받은 챌린지 보상 합 (기준일 이하)."""
        rows = await conn.execute_query_dict(CHALLENGE_GRANTED_SQL, [user_id, final_date])
        return {row["reward_date"]: int(row["total"]) for row in rows}

    async def lock_user_if_active(self, user_id: int, conn: BaseDBAsyncClient) -> bool:
        """users 행을 공유 잠금으로 읽고 활성인지 (삭제 처리가 먼저 커밋했으면 False). 트랜잭션 안에서 부를 것."""
        rows = await conn.execute_query_dict(LOCK_USER_SHARE_SQL, [user_id])
        return bool(rows) and bool(rows[0]["is_active"])

    async def insert_ignore(
        self,
        conn: BaseDBAsyncClient,
        *,
        user_id: int,
        source: DropSource,
        amount: int,
        idempotency_key: str,
        created_at: datetime,
        challenge_id: int | None = None,
        reward_date: date | None = None,
        reward_mode: RewardMode | None = None,
    ) -> bool:
        """행 하나를 넣고 새로 넣었으면 True. 이미 있으면 그대로 두고 False (유니크 두 개 중 어느 쪽이든)."""
        affected, _ = await conn.execute_query(
            INSERT_IGNORE_SQL,
            [
                user_id,
                source.value,
                amount,
                idempotency_key,
                challenge_id,
                reward_date,
                reward_mode.value if reward_mode else None,
                created_at,
            ],
        )
        return affected == 1
