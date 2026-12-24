"""8장 짝꿍 관계 (api.md 8-2~8-6). 짝꿍에게 보이는 건 닉네임뿐 (REQ-PAIR-003)."""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Any, Final, Literal

from fastapi import BackgroundTasks, HTTPException, status
from tortoise import BaseDBAsyncClient
from tortoise.exceptions import IntegrityError
from tortoise.transactions import in_transaction

from app.core import default_logger as logger
from app.core.exceptions import AppError, ErrorCode
from app.dtos.pairs import PairEndExpectedStatus
from app.models.pairs import PairStatus
from app.models.users import User
from app.repositories.pair_repository import PairRepository, is_pair_key_conflict
from app.services.active_user import lock_active_user
from app.services.health_log_rules import KST
from app.services.invite_email import invite_html
from app.services.mail import send_mail
from app.services.meal_feedback_rules import as_kst
from app.services.pair_challenge_exit import leave_pair_challenges, leave_shared_group_challenges
from app.services.pair_invite_url import email_invite_url, invite_url

INVITE_CODE_BYTES: Final = 32  # secrets.token_urlsafe(32) → 43자, 추측 불가능 (api.md 8-2)
INVITE_TTL: Final = timedelta(days=7)  # created_at 기준, 정확히 7일이 되는 순간부터 만료 (컬럼 없음)
MAX_VALID_INVITES: Final = 5  # 만료 전 PENDING 초대 1인당 최대 개수
EMAIL_INVITE_DAILY_LIMIT: Final = 10  # 보낸 사람당 KST 하루 이메일 초대 수, 취소 포함 (12/18 팀장)
EMAIL_INVITE_CODE_PREFIX: Final = "email/"  # 이메일 초대 행 invite_code 자리값. "/"라 경로 API·/invite/:code에 안 맞음

OWN_EMAIL_DETAIL: Final = "내 이메일로는 초대할 수 없어요."
EMAIL_INVITE_DAILY_LIMIT_DETAIL: Final = "오늘 보낼 수 있는 초대 메일을 다 보냈어요. 내일 다시 보내 주세요."
INVITE_MAIL_SUBJECT: Final = "[Pair n Care] {nickname}님이 짝꿍 초대를 보냈어요"
INVITE_MAIL_BODY: Final = (
    "{nickname}님이 Pair n Care에서 짝꿍이 되어 달라고 초대했어요.\n"
    "아래 링크를 열고 로그인하면 초대를 확인할 수 있어요. 링크는 7일 동안 쓸 수 있어요.\n\n"
    "{url}\n\n"
    "처음이라면 이 링크에서 회원가입과 건강 설문을 마친 뒤 초대를 볼 수 있어요.\n"
    "초대받을 일이 없다면 이 메일은 무시해 주세요."
)

TOO_MANY_INVITES_DETAIL: Final = "보낸 초대가 많아요. 안 쓰는 초대를 먼저 취소해 주세요."
INVITE_NOT_FOUND_DETAIL: Final = "초대를 찾을 수 없어요."
INVITE_USED_DETAIL: Final = "이미 사용된 초대예요."
INVITE_EXPIRED_DETAIL: Final = "초대 링크가 만료됐어요. 새 링크를 받아 주세요."
OWN_INVITE_DETAIL: Final = "내가 보낸 초대는 수락할 수 없어요."
ALREADY_PAIRED_DETAIL: Final = "이미 짝꿍이에요."
PAIR_NOT_FOUND_DETAIL: Final = "짝꿍을 찾을 수 없어요."
PAIR_STATUS_CHANGED_DETAIL: Final = "그사이 짝꿍 상태가 바뀌었어요. 목록을 다시 불러와 주세요."


def now_kst() -> datetime:
    """지금(KST). 만료 경계 테스트에서 고정하려고 함수로 둠."""
    return datetime.now(KST)


def expired_on_or_before(now: datetime) -> datetime:
    """이 시각 이하에 만든 초대는 만료 (= 정확히 7일이 되는 순간부터). 8-2 개수 세기·8-3 상태·8-4 410·8-5 PENDING 목록이 같은 기준."""
    return now - INVITE_TTL


def is_expired_invite(created_at: datetime, now: datetime) -> bool:
    """만든 지 정확히 7일이 되는 순간부터 True (8-3 EXPIRED·8-4 410 공통)."""
    return as_kst(created_at) <= expired_on_or_before(now)


def preview_status(pair_status: PairStatus, created_at: datetime, now: datetime) -> str:
    """8-3 응답 상태. 만료된 PENDING만 EXPIRED (DB 값은 PENDING 그대로), ACCEPTED·ENDED는 그대로."""
    if pair_status == PairStatus.PENDING and is_expired_invite(created_at, now):
        return "EXPIRED"
    return pair_status


type PairListStatus = Literal["ACCEPTED", "PENDING"]  # 8-5 status (그 밖의 값은 422)


def hash_invite_token(token: str) -> str:
    """이메일 초대 토큰의 SHA-256 hex. DB에는 이 값만 저장 (토큰이 32바이트 랜덤이라 솔트 없이 충분)."""
    return hashlib.sha256(token.encode()).hexdigest()


def kst_day_start(now: datetime) -> datetime:
    """하루 상한의 날짜 경계 (KST 00:00)."""
    return as_kst(now).replace(hour=0, minute=0, second=0, microsecond=0)


def one_line(text: str) -> str:
    """메일에 넣을 닉네임용: 줄바꿈·연속 공백을 공백 하나로 (헤더에 줄바꿈이 있으면 메시지를 만들 수 없음). 닉네임은 길이만 검사함."""
    return " ".join(text.split())


def confirmed_invitee(found: dict[str, Any] | None, locked: dict[int, dict[str, Any]]) -> tuple[int | None, str | None]:
    """잠근 시점에도 활성이고 처음 찾은 이메일 그대로인 회원만 (대상 id, 저장된 주소). 아니면 미가입과 똑같이 (None, None)."""
    if found is None:
        return None, None
    row = locked.get(found["id"])
    if row is None or not row["is_active"] or row["email"] != found["email"]:
        return None, None
    return found["id"], row["email"]


async def send_invite_mail(to: str, nickname: str, url: str, pair_id: int) -> None:
    """응답 뒤 BackgroundTasks로 보냄. 어떤 예외든 여기서 잡음 (주소·토큰은 로그에 안 남김, send_mail이 가린 주소만)."""
    name = one_line(nickname)
    try:
        await send_mail(
            to=to,
            subject=INVITE_MAIL_SUBJECT.format(nickname=name),
            body=INVITE_MAIL_BODY.format(nickname=name, url=url),
            html=invite_html(name, url),
        )
    except Exception as error:  # noqa: BLE001 - 응답은 이미 나갔고, 실패를 보낸 사람에게 알리지 않음 (가입 여부 비노출)
        logger.warning("짝꿍 초대 메일 실패 : pair_id=%s %s", pair_id, type(error).__name__)


def make_pair_key(user_id: int, other_user_id: int) -> str:
    """ "작은 id:큰 id" (숫자 기준). A→B·B→A가 같은 값이 되어 pair_key 유니크가 중복 짝꿍을 막음 (api.md 8-4)."""
    small, large = sorted((user_id, other_user_id))
    return f"{small}:{large}"


class PairService:
    def __init__(self) -> None:
        self._pairs = PairRepository()

    async def create_invite(self, user: User) -> dict[str, Any]:
        """8-2 초대 링크 만들기. 만료 전 PENDING이 이미 5개면 409.

        세기와 만들기를 한 트랜잭션에서 내 User 행을 잠근 뒤 해서, 동시에 눌러도 5개를 넘지 않음.
        """
        invite_code = secrets.token_urlsafe(INVITE_CODE_BYTES)
        async with in_transaction() as conn:
            await lock_active_user(user.id, conn)
            await self._check_valid_limit(user.id, conn)
            pair = await self._pairs.create_invite(user.id, invite_code, conn)
        return {
            "pair_id": pair.id,
            "invite_code": pair.invite_code,
            "invite_url": invite_url(pair.invite_code),
            "status": pair.status,
            "created_at": as_kst(pair.created_at).isoformat(),
        }

    async def create_email_invite(self, user: User, email: str, background_tasks: BackgroundTasks) -> dict[str, Any]:
        """8-2 이메일 초대. 응답은 받는 사람 가입 여부와 상관없이 같음 (api.md 8-2).

        판단 순서: 내 이메일 409 → 5개 409 → 하루 10번 429. 대상 조회 결과는 내 이메일 판단 말고는 응답에 안 씀.
        대상 조회는 트랜잭션 밖에서 먼저 함: 잠금 전에 읽으면 그 시점 스냅샷이 고정돼 동시에 커밋된 초대를 못 셈.
        트랜잭션 첫 문장은 나와 대상의 users 행 잠금 (id 순서, 서로 초대해도 교착 없음). 잠근 값으로 대상이 아직
        활성이고 이메일이 그대로인지 다시 맞춰 보고, 아니면 미가입과 똑같이 처리 (대상 null).
        메일은 가입 전인 사람에게도 보냄 : 링크로 가입해서 수락하게 (12/21 팀장). 회원이면 저장된 주소, 아니면 입력한 주소로.
        토큰 원문은 메일에만 쓰고 저장하지 않음 (token_hash만). 보낸 사람에게도 안 줌 : 미가입 초대는 링크를 가진
        사람이면 열 수 있어서, 보낸 사람이 다른 계정으로 열어 보면 가입 여부를 알 수 있음.
        """
        found = await self._pairs.find_active_invitee(email)
        if (found is not None and found["id"] == user.id) or email.casefold() == user.email.casefold():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=OWN_EMAIL_DETAIL)
        token = secrets.token_urlsafe(INVITE_CODE_BYTES)
        placeholder_code = EMAIL_INVITE_CODE_PREFIX + secrets.token_urlsafe(INVITE_CODE_BYTES)  # 토큰과 무관
        lock_ids = {user.id} if found is None else {user.id, found["id"]}
        async with in_transaction() as conn:
            locked = await self._pairs.lock_users_in_id_order(lock_ids, conn)
            await lock_active_user(user.id, conn)  # 이미 잠근 행, 탈퇴했으면 401
            await self._check_valid_limit(user.id, conn)
            sent_today = await self._pairs.count_email_invites_since(user.id, kst_day_start(now_kst()), conn)
            if sent_today >= EMAIL_INVITE_DAILY_LIMIT:
                raise AppError(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=EMAIL_INVITE_DAILY_LIMIT_DETAIL,
                    code=ErrorCode.PAIR_INVITE_DAILY_LIMIT,
                )
            invitee_user_id, to = confirmed_invitee(found, locked)
            pair = await self._pairs.create_email_invite(
                user.id, placeholder_code, hash_invite_token(token), invitee_user_id, conn
            )
        background_tasks.add_task(send_invite_mail, to or email, user.nickname, email_invite_url(token), pair.id)
        return {
            "pair_id": pair.id,
            "invite_code": None,
            "invite_url": None,
            "status": pair.status,
            "created_at": as_kst(pair.created_at).isoformat(),
        }

    async def _check_valid_limit(self, user_id: int, conn: BaseDBAsyncClient) -> None:
        """내 User 행을 잠근 뒤에 부름. 만료 전 PENDING(공유·이메일 합산)이 5개면 409."""
        valid_count = await self._pairs.count_valid_invites(user_id, expired_on_or_before(now_kst()), conn)
        if valid_count >= MAX_VALID_INVITES:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=TOO_MANY_INVITES_DETAIL)

    async def preview_invite(self, invite_code: str) -> dict[str, Any]:
        """8-3 초대 미리보기. 링크를 가진 로그인 사용자 누구나, 보낸 사람 닉네임만. 조회만 하고 DB는 안 바꿈.

        이메일 초대는 이 경로로 찾지 않음 (없는 코드와 같은 404, 8-3b로만).
        """
        invite = await self._pairs.find_invite_preview(invite_code)
        if invite is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=INVITE_NOT_FOUND_DETAIL)
        return preview_body(invite)

    async def preview_email_invite(self, user: User, token: str) -> dict[str, Any]:
        """8-3b. 메일을 받은 사람만. 없음·대상 아님·보낸 본인은 상태와 상관없이 같은 404."""
        invite = await self._pairs.find_email_invite_preview(hash_invite_token(token))
        if invite is None or not can_open_email_invite(invite, user.id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=INVITE_NOT_FOUND_DETAIL)
        return preview_body(invite)

    async def accept_email_invite(self, user: User, token: str) -> dict[str, Any]:
        """8-4b. 행을 잠근 뒤 대상 확인(잠근 값으로) → 404, 그 뒤는 8-4와 같은 검사·갱신."""
        async with in_transaction() as conn:
            await lock_active_user(user.id, conn)  # 잠금 순서는 계정 삭제와 같이 users → pairs
            invite = await self._pairs.lock_email_invite(hash_invite_token(token), conn)
            if invite is None or not can_open_email_invite(invite, user.id):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=INVITE_NOT_FOUND_DETAIL)
            return await self._accept_locked(user, invite, conn)

    async def claim_email_invite(self, user: User, token: str) -> None:
        """8-4c 받은 초대를 내 계정에 연결 → 탭을 닫거나 다시 로그인해도 8-5b에 남음. 수락은 아님.

        못 하는 이유(없음·남의 것·보낸 본인·끝남·만료)는 모두 같은 404.
        """
        now = now_kst()
        if not await self._pairs.claim_email_invite(hash_invite_token(token), user.id, now, expired_on_or_before(now)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=INVITE_NOT_FOUND_DETAIL)

    async def list_received_invites(self, user: User) -> dict[str, Any]:
        """8-5b 내가 받은 만료 전 이메일 초대. 이미 짝꿍인 사람이 보낸 건 수락할 수 없어서 뺌."""
        invites = await self._pairs.list_received(user.id, expired_on_or_before(now_kst()))
        if not invites:
            return {"items": []}
        accepted = await self._pairs.list_accepted(user.id)
        partner_ids = {pair["requester_id"] for pair in accepted} | {pair["partner_id"] for pair in accepted}
        return {
            "items": [
                {
                    "pair_id": invite["id"],
                    "requester_nickname": invite["requester_nickname"],
                    "status": PairStatus.PENDING,
                    "expires_at": (as_kst(invite["created_at"]) + INVITE_TTL).isoformat(),
                }
                for invite in invites
                if invite["requester_id"] not in partner_ids
            ]
        }

    async def accept_received_invite(self, user: User, pair_id: int) -> dict[str, Any]:
        """8-4d 내 계정에 연결된 초대를 토큰 없이 수락. 행을 잠근 뒤 8-4와 같은 검사·갱신."""
        async with in_transaction() as conn:
            invite = await self._pairs.lock_received(pair_id, user.id, conn)
            if invite is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=INVITE_NOT_FOUND_DETAIL)
            return await self._accept_locked(user, invite, conn)

    async def accept_invite(self, user: User, invite_code: str) -> dict[str, Any]:
        """8-4 초대 수락. 한 트랜잭션에서 초대 행을 잠근 뒤 검사하고 기존 행을 갱신.

        검사 순서(api.md 8-4): 없음 404 → PENDING 아님 409 → 만료 410 → 내 초대 400 (내 만료 초대는 410)
        → 이미 짝꿍 409 (미리 조회하지 않고 pair_key UNIQUE 충돌로 판단, A→B·B→A 모두 같은 키).
        지금 시각은 잠금을 얻은 뒤에 재서(잠금 대기 중 만료 반영) 만료 판단과 accepted_at에 같은 값을 씀.
        partner는 수락한 나 기준 상대방(초대한 사람)의 user_id·닉네임만.
        """
        async with in_transaction() as conn:
            await lock_active_user(user.id, conn)  # 잠금 순서는 계정 삭제와 같이 users → pairs
            invite = await self._pairs.lock_invite(invite_code, conn)
            if invite is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=INVITE_NOT_FOUND_DETAIL)
            return await self._accept_locked(user, invite, conn)

    async def _accept_locked(self, user: User, invite: dict[str, Any], conn: BaseDBAsyncClient) -> dict[str, Any]:
        """잠근 초대 행으로 8-4 검사(PENDING 아님 409 → 만료 410 → 내 초대 400 → 이미 짝꿍 409)와 수락 갱신."""
        accepted_at = now_kst()
        if invite["status"] != PairStatus.PENDING:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=INVITE_USED_DETAIL)
        if is_expired_invite(invite["created_at"], accepted_at):
            raise HTTPException(status_code=status.HTTP_410_GONE, detail=INVITE_EXPIRED_DETAIL)
        requester_id = invite["requester_id"]
        if requester_id == user.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=OWN_INVITE_DETAIL)
        pair_key = make_pair_key(user.id, requester_id)
        try:
            await self._pairs.accept_invite(invite["id"], user.id, accepted_at, pair_key, conn)
        except IntegrityError as error:
            if not is_pair_key_conflict(error):
                raise
            # 트랜잭션 안에서 던져서 롤백됨 → 새 초대는 PENDING 그대로
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ALREADY_PAIRED_DETAIL) from None
        # 응답용 닉네임도 커밋 전에 같은 트랜잭션에서 읽음 → 조회가 실패하면 수락도 롤백 (api.md 8-4)
        requester_nickname = await self._pairs.get_nickname(requester_id, conn)
        return {
            "pair_id": invite["id"],
            "partner": {"user_id": requester_id, "nickname": requester_nickname},
            "status": PairStatus.ACCEPTED,
            "accepted_at": accepted_at.isoformat(),
        }

    async def list_pairs(self, user: User, pair_status: PairListStatus) -> dict[str, Any]:
        """8-5 내 짝꿍(ACCEPTED) 또는 내가 보낸 만료 전 초대(PENDING). 조회만 하고 DB는 안 바꿈."""
        if pair_status == PairStatus.PENDING:
            invites = await self._pairs.list_valid_invites(user.id, expired_on_or_before(now_kst()))
            return {"items": [pending_item(invite) for invite in invites]}
        pairs = await self._pairs.list_accepted(user.id)
        return {"items": [accepted_item(pair, user.id) for pair in pairs]}

    async def end_pair(
        self, user: User, pair_id: int, expected_status: PairEndExpectedStatus | None = None
    ) -> dict[str, Any]:
        """8-6 초대 취소·짝꿍 끊기. 한 트랜잭션에서 행을 잠근 뒤 권한을 보고 ENDED로 (행은 지우지 않음).

        없음·권한 없음·이미 ENDED는 모두 같은 404 (남의 관계가 있는지 알 수 없게).
        그다음 화면에서 본 상태(expected_status)와 잠근 뒤 상태가 다르면 409, 바꾸지 않음 (#306: 대기 중 초대를
        취소했는데 그사이 수락됐으면 짝꿍이 해제되던 문제). 404를 먼저 봐서 남의 관계 상태는 드러나지 않음.
        expected_status가 없으면(옛 화면) 비교 없이 잠근 시점 상태대로 처리 → 이 경우엔 #306 경합을 막지 못함.
        맺어진 짝꿍(ACCEPTED)을 끊으면 같은 트랜잭션에서 진행 중 1:1 챌린지의 끊은 사람을 LEFT로
        (잠금 순서 pairs → challenges → 참여 행). 남은 사람은 8-8 decision_required로 "종료 / 혼자 계속"을 고름.
        이어서 두 사람이 함께 있는 진행 중 1:N 챌린지를 정리 (끊은 사람 LEFT·호스트 넘기기 또는 수락 전 초대만 LEFT, 8-6)
        """
        async with in_transaction() as conn:
            pair = await self._pairs.lock_pair(pair_id, conn)
            if pair is None or not can_end_pair(pair, user.id):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=PAIR_NOT_FOUND_DETAIL)
            if expected_status is not None and pair["status"] != expected_status:  # 바꾸기 전에 나가서 DB 그대로
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=PAIR_STATUS_CHANGED_DETAIL,
                    code=ErrorCode.PAIR_STATUS_CHANGED,
                )
            now = now_kst()
            await self._pairs.end_pair(pair_id, now, conn)
            if pair["status"] == PairStatus.ACCEPTED:  # 대기 중 초대(PENDING) 취소엔 묶인 챌린지가 없음
                await leave_pair_challenges(pair_id, user.id, now, conn)
                other_id = pair["partner_id"] if pair["requester_id"] == user.id else pair["requester_id"]
                if other_id is not None:  # ACCEPTED면 늘 있음 (타입상 null 가능)
                    await leave_shared_group_challenges(user.id, other_id, now, conn)
        return {"pair_id": pair_id, "status": PairStatus.ENDED}


def can_open_email_invite(invite: dict[str, Any], user_id: int) -> bool:
    """보낼 때 회원이었으면 그 회원만. 가입 전이었으면(대상 null) 메일의 링크를 가진 사람, 보낸 본인은 빼고 (12/21)."""
    if invite["invitee_user_id"] is not None:
        return bool(invite["invitee_user_id"] == user_id)
    return bool(invite["requester_id"] != user_id)


def can_end_pair(pair: dict[str, Any], user_id: int) -> bool:
    """PENDING은 보낸 사람만(만료돼도 취소 가능), ACCEPTED는 두 사람 누구나, ENDED는 아무도."""
    if pair["status"] == PairStatus.PENDING:
        return bool(pair["requester_id"] == user_id)
    if pair["status"] == PairStatus.ACCEPTED:
        return user_id in (pair["requester_id"], pair["partner_id"])
    return False


def accepted_item(pair: dict[str, Any], user_id: int) -> dict[str, Any]:
    """partner는 보는 사람 기준 상대방 (내가 requester면 partner 쪽, 아니면 requester 쪽)."""
    if pair["requester_id"] == user_id:
        partner = {"user_id": pair["partner_id"], "nickname": pair["partner_nickname"]}
    else:
        partner = {"user_id": pair["requester_id"], "nickname": pair["requester_nickname"]}
    return {
        "pair_id": pair["id"],
        "partner": partner,
        "status": PairStatus.ACCEPTED,
        "accepted_at": as_kst(pair["accepted_at"]).isoformat(),
    }


def preview_body(invite: dict[str, Any]) -> dict[str, Any]:
    """8-3·8-3b 응답 (보낸 사람 닉네임·상태·만료 시각만)."""
    return {
        "requester_nickname": invite["requester_nickname"],
        "status": preview_status(invite["status"], invite["created_at"], now_kst()),
        "expires_at": (as_kst(invite["created_at"]) + INVITE_TTL).isoformat(),
    }


def pending_item(invite: dict[str, Any]) -> dict[str, Any]:
    """아직 받는 사람이 없어 partner는 null. created_at으로 프론트가 만료 시각을 계산.

    이메일 초대는 토큰 원문이 없어 invite_url null (재복사 불가), 받는 사람 정보도 안 내려줌.
    """
    return {
        "pair_id": invite["id"],
        "partner": None,
        "status": PairStatus.PENDING,
        "invite_url": None if invite["is_email_invite"] is True else invite_url(invite["invite_code"]),
        "created_at": as_kst(invite["created_at"]).isoformat(),
    }
