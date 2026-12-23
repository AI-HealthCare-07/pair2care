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

    async def count_email_invites_since(
        self, requester_id: int, created_from: datetime, using_db: BaseDBAsyncClient
    ) -> int:
        """8-2 하루 상한: created_from 이후 만든 이메일 초대 수 (상태 무관, 취소한 것도 셈. 공유 링크는 안 셈)."""
        return (
            await self._model.filter(requester_id=requester_id, is_email_invite=True, created_at__gte=created_from)
            .using_db(using_db)
            .count()
        )

    async def create_email_invite(
        self,
        requester_id: int,
        placeholder_code: str,
        token_hash: str,
        invitee_user_id: int | None,
        using_db: BaseDBAsyncClient,
    ) -> Pair:
        """8-2 이메일 초대 1행. 토큰 원문은 받지 않음 (해시만 저장)."""
        return await self._model.create(
            requester_id=requester_id,
            invite_code=placeholder_code,
            token_hash=token_hash,
            invitee_user_id=invitee_user_id,
            is_email_invite=True,
            status=PairStatus.PENDING,
            using_db=using_db,
        )

    async def find_active_invitee(self, email: str) -> dict[str, Any] | None:
        """8-2 받는 사람: 가입한 활성 회원의 id·저장된 email만. users.email 콜레이션대로 대소문자 무시.

        잠금 전 조회라 잠근 뒤 `lock_users_in_id_order` 값으로 다시 맞춰 봄 (그 사이 탈퇴·이메일 변경).
        """
        return await User.filter(email=email, is_active=True).first().values("id", "email")

    async def lock_users_in_id_order(
        self, user_ids: set[int], using_db: BaseDBAsyncClient
    ) -> dict[int, dict[str, Any]]:
        """users 행을 id 작은 순서로 한 행씩 잠그고 잠근 시점의 email·is_active를 돌려줌 (없는 id는 빠짐).

        서로 이메일 초대할 때 각자 자기 행만 잠그면 상대 행 FK 검사(공유 잠금)에서 교착이 남. 두 트랜잭션이
        같은 순서로 잠그게 하려고 IN 한 문장(실행 계획에 맡김) 대신 id 순서대로 문장을 나눔.
        `.values()`는 FOR UPDATE를 넘기지 않아서(Tortoise ValuesQuery) 모델 조회에 `.only()`로 칼럼만 줄임.
        """
        locked: dict[int, dict[str, Any]] = {}
        for user_id in sorted(user_ids):
            user = (
                await User.filter(id=user_id)
                .using_db(using_db)
                .select_for_update()
                .only("id", "email", "is_active")
                .first()
            )
            if user is not None:
                locked[user_id] = {"email": user.email, "is_active": user.is_active}
        return locked

    async def find_invite_preview(self, invite_code: str) -> dict[str, Any] | None:
        """8-3 미리보기에 필요한 값만 (보낸 사람은 닉네임만 가져옴, REQ-PAIR-003). 없는 코드·이메일 초대면 None.

        이메일 초대는 SQL이 아니라 여기서 거름: `exclude(is_email_invite=True)`는 NULL인 기존 행까지 빼 버림.
        """
        invite = await (
            self._model.filter(invite_code=invite_code)
            .first()
            .values("status", "created_at", "is_email_invite", requester_nickname="requester__nickname")
        )
        if invite is None or invite.pop("is_email_invite") is True:
            return None
        return invite

    async def find_email_invite_preview(self, token_hash: str) -> dict[str, Any] | None:
        """8-3b 이메일 초대 미리보기 값 + 열 수 있는 사람 확인용 requester_id·invitee_user_id. 없으면 None."""
        return await (
            self._model.filter(token_hash=token_hash, is_email_invite=True)
            .first()
            .values("status", "created_at", "requester_id", "invitee_user_id", requester_nickname="requester__nickname")
        )

    async def claim_email_invite(self, token_hash: str, user_id: int, now: datetime, created_after: datetime) -> bool:
        """8-4c 대상이 없는(가입 전에 보낸) 유효한 초대를 이 회원의 것으로. 이미 이 회원 것이면 그대로 True.

        조건부 UPDATE 한 문장이라 둘이 동시에 와도 한 명만 됨. 보낸 본인, 끝난 초대, 만료된 초대는 False.
        """
        invite = self._model.filter(
            token_hash=token_hash, is_email_invite=True, status=PairStatus.PENDING, created_at__gt=created_after
        )
        await (
            invite.filter(invitee_user_id=None)
            .exclude(requester_id=user_id)
            .update(invitee_user_id=user_id, updated_at=now)
        )
        return await invite.filter(invitee_user_id=user_id).exists()

    async def list_received(self, user_id: int, created_after: datetime) -> list[dict[str, Any]]:
        """8-5b 내가 받은 만료 전 이메일 초대. 최신 먼저. 보낸 사람은 닉네임만 (REQ-PAIR-003)."""
        return await (
            self._model.filter(
                invitee_user_id=user_id,
                is_email_invite=True,
                status=PairStatus.PENDING,
                created_at__gt=created_after,
                requester__is_active=True,
            )
            .order_by("-created_at", "-id")
            .values("id", "requester_id", "created_at", requester_nickname="requester__nickname")
        )

    async def lock_received(self, pair_id: int, user_id: int, using_db: BaseDBAsyncClient) -> dict[str, Any] | None:
        """8-4d 내가 받은 이메일 초대 행을 잠그고 수락 판단 값. 없거나 남의 것이면 None."""
        pair = (
            await self._model.filter(id=pair_id, invitee_user_id=user_id, is_email_invite=True)
            .using_db(using_db)
            .select_for_update()
            .first()
        )
        return None if pair is None else await self._read_locked(pair.id, using_db)

    async def lock_invite(self, invite_code: str, using_db: BaseDBAsyncClient) -> dict[str, Any] | None:
        """8-4 초대 행을 잠그고(select_for_update) 수락 판단에 필요한 값만. 없는 코드·이메일 초대면 None.

        `.values()`에는 FOR UPDATE가 안 붙어서 모델로 잠근 뒤 같은 트랜잭션에서 값을 읽음.
        """
        pair = await self._model.filter(invite_code=invite_code).using_db(using_db).select_for_update().first()
        if pair is None or pair.is_email_invite is True:  # NULL인 기존 행은 공유 링크
            return None
        return await self._read_locked(pair.id, using_db)

    async def lock_email_invite(self, token_hash: str, using_db: BaseDBAsyncClient) -> dict[str, Any] | None:
        """8-4b 이메일 초대 행을 잠그고 수락 판단 값 + invitee_user_id. 없으면 None."""
        pair = (
            await self._model.filter(token_hash=token_hash, is_email_invite=True)
            .using_db(using_db)
            .select_for_update()
            .first()
        )
        return None if pair is None else await self._read_locked(pair.id, using_db)

    async def _read_locked(self, pair_id: int, using_db: BaseDBAsyncClient) -> dict[str, Any] | None:
        return await (
            self._model.filter(id=pair_id)
            .using_db(using_db)
            .first()
            .values("id", "requester_id", "invitee_user_id", "status", "created_at")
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

    async def lock_accepted(self, user_id: int, partner_id: int, using_db: BaseDBAsyncClient) -> Pair | None:
        """8-15 지금 맺어진 두 사람의 관계를 잠금. 누가 보낸 초대인지는 상관없음."""
        return await (
            self._model.filter(
                Q(requester_id=user_id, partner_id=partner_id) | Q(requester_id=partner_id, partner_id=user_id),
                status=PairStatus.ACCEPTED,
            )
            .using_db(using_db)
            .select_for_update()
            .first()
        )

    async def list_valid_invites(self, requester_id: int, created_after: datetime) -> list[dict[str, Any]]:
        """8-5 내가 보낸 만료 전(created_at > created_after) PENDING. 최신 먼저, 같으면 id 큰 것 먼저."""
        return await (
            self._model.filter(requester_id=requester_id, status=PairStatus.PENDING, created_at__gt=created_after)
            .order_by("-created_at", "-id")
            .values("id", "invite_code", "is_email_invite", "created_at")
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
