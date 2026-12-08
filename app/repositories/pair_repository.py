"""8장 짝꿍 관계(pairs) 저장소 (api.md 8-2~8-6)."""

from datetime import datetime
from typing import Any, Final

from tortoise import BaseDBAsyncClient
from tortoise.exceptions import IntegrityError
from tortoise.expressions import Q

from app.models.pairs import Pair, PairStatus
from app.models.users import User

DUPLICATE_ENTRY_ERRNO: Final = 1062  # MySQL ER_DUP_ENTRY
PAIR_KEY_INDEX: Final = "pairs.pair_key"  # pair_key UNIQUE 인덱스 (MySQL 8 메시지의 '테이블.인덱스')


def is_pair_key_conflict(error: IntegrityError) -> bool:
    """pair_key UNIQUE 충돌만 True. 다른 유니크(invite_code)·FK 위반 등은 False.

    Tortoise가 asyncmy 예외를 감싸서 args[0]에 원래 예외가 있음:
    (1062, "Duplicate entry '1:2' for key 'pairs.pair_key'")
    """
    db_error_args: tuple[Any, ...] = getattr(error.args[0], "args", ()) if error.args else ()
    if len(db_error_args) < 2 or db_error_args[0] != DUPLICATE_ENTRY_ERRNO:
        return False
    return str(db_error_args[1]).endswith(f"for key '{PAIR_KEY_INDEX}'")


class PairRepository:
    def __init__(self) -> None:
        self._model = Pair

    async def lock_requester(self, user_id: int, using_db: BaseDBAsyncClient) -> None:
        """같은 사람의 초대 만들기를 한 줄로 세움 (트랜잭션 안에서 User 행 잠금, health_logs와 같은 방식)."""
        await User.filter(id=user_id).using_db(using_db).select_for_update().first()

    async def count_valid_invites(self, requester_id: int, created_after: datetime, using_db: BaseDBAsyncClient) -> int:
        """만료 전(created_at > created_after) PENDING만. 만료·ACCEPTED·ENDED는 세지 않음.

        created_after는 서비스의 `expired_on_or_before(now)` (8-3 EXPIRED 판단과 같은 기준).
        """
        return (
            await self._model.filter(requester_id=requester_id, status=PairStatus.PENDING, created_at__gt=created_after)
            .using_db(using_db)
            .count()
        )

    async def create_invite(self, requester_id: int, invite_code: str, using_db: BaseDBAsyncClient) -> Pair:
        """8-2 보낸 초대 1행 (받는 사람·pair_key는 수락할 때 채움)."""
        return await self._model.create(
            requester_id=requester_id, invite_code=invite_code, status=PairStatus.PENDING, using_db=using_db
        )

    async def find_invite_preview(self, invite_code: str) -> dict[str, Any] | None:
        """8-3 미리보기에 필요한 값만 (보낸 사람은 닉네임만 가져옴, REQ-PAIR-003). 없는 코드면 None."""
        return await (
            self._model.filter(invite_code=invite_code)
            .first()
            .values("status", "created_at", requester_nickname="requester__nickname")
        )

    async def lock_invite(self, invite_code: str, using_db: BaseDBAsyncClient) -> dict[str, Any] | None:
        """8-4 초대 행을 잠그고(select_for_update) 수락 판단에 필요한 값만. 없는 코드면 None.

        `.values()`에는 FOR UPDATE가 안 붙어서 모델로 잠근 뒤 같은 트랜잭션에서 값을 읽음.
        """
        pair = await self._model.filter(invite_code=invite_code).using_db(using_db).select_for_update().first()
        if pair is None:
            return None
        return await (
            self._model.filter(id=pair.id)
            .using_db(using_db)
            .first()
            .values("id", "requester_id", "status", "created_at")
        )

    async def accept_invite(
        self, pair_id: int, partner_id: int, accepted_at: datetime, pair_key: str, using_db: BaseDBAsyncClient
    ) -> None:
        """8-4 기존 초대 행을 ACCEPTED로 갱신 (새 행 없음). pair_key 유니크가 같은 두 사람의 중복 짝꿍을 막음.

        QuerySet.update()는 auto_now가 돌지 않아 updated_at을 직접 넣음.
        """
        await (
            self._model.filter(id=pair_id)
            .using_db(using_db)
            .update(
                partner_id=partner_id,
                status=PairStatus.ACCEPTED,
                accepted_at=accepted_at,
                pair_key=pair_key,
                updated_at=accepted_at,
            )
        )

    async def list_accepted(self, user_id: int) -> list[dict[str, Any]]:
        """8-5 내가 requester든 partner든 ACCEPTED인 관계. 최신 수락 먼저, 같으면 id 큰 것 먼저.

        양쪽 닉네임을 같이 가져와 서비스가 상대방 쪽만 골라 씀 (다른 회원 정보는 안 가져옴).
        """
        return await (
            self._model.filter(Q(requester_id=user_id) | Q(partner_id=user_id), status=PairStatus.ACCEPTED)
            .order_by("-accepted_at", "-id")
            .values(
                "id",
                "requester_id",
                "partner_id",
                "accepted_at",
                requester_nickname="requester__nickname",
                partner_nickname="partner__nickname",
            )
        )

    async def list_valid_invites(self, requester_id: int, created_after: datetime) -> list[dict[str, Any]]:
        """8-5 내가 보낸 만료 전(created_at > created_after) PENDING. 최신 먼저, 같으면 id 큰 것 먼저."""
        return await (
            self._model.filter(requester_id=requester_id, status=PairStatus.PENDING, created_at__gt=created_after)
            .order_by("-created_at", "-id")
            .values("id", "invite_code", "created_at")
        )

    async def lock_pair(self, pair_id: int, using_db: BaseDBAsyncClient) -> dict[str, Any] | None:
        """8-6 관계 행을 잠그고(select_for_update) 끊기 권한 판단에 필요한 값만. 없는 id면 None."""
        pair = await self._model.filter(id=pair_id).using_db(using_db).select_for_update().first()
        if pair is None:
            return None
        return await (
            self._model.filter(id=pair.id)
            .using_db(using_db)
            .first()
            .values("id", "requester_id", "partner_id", "status")
        )

    async def end_pair(self, pair_id: int, ended_at: datetime, using_db: BaseDBAsyncClient) -> None:
        """8-6 행은 남기고 ENDED로. pair_key를 비워 나중에 같은 두 사람이 다시 짝꿍 맺기 가능.

        보낸 사람·받은 사람·코드·created_at·accepted_at은 그대로 (이력). updated_at은 직접 넣음 (update()는 auto_now 안 돔).
        """
        await (
            self._model.filter(id=pair_id)
            .using_db(using_db)
            .update(status=PairStatus.ENDED, pair_key=None, updated_at=ended_at)
        )

    async def get_nickname(self, user_id: int, using_db: BaseDBAsyncClient) -> str | None:
        """짝꿍에게 보여 줄 닉네임만 (REQ-PAIR-003, 다른 회원 정보는 가져오지 않음).

        8-4 수락 트랜잭션 안에서 같은 연결로 읽음 → 조회가 실패하면 수락 갱신도 함께 롤백. 잠그지 않는 일반 조회.
        """
        row = await User.filter(id=user_id).using_db(using_db).first().values("nickname")
        return None if row is None else row["nickname"]
