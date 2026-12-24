"""계정 삭제 요청과 처리 (api.md 2-9, 14-5, 14-6). 사용자는 요청만 하고, 지우는 건 총괄이 백오피스에서 누름.

지우는 범위는 약관, api.md 2-8, operations.md 1-2와 같음. 바꾸면 세 곳을 같이 고칠 것.
"""

from datetime import date, datetime, timedelta
from typing import Any, Final

from fastapi import BackgroundTasks, HTTPException, status
from starlette.concurrency import run_in_threadpool
from tortoise import BaseDBAsyncClient
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from app.core import config, default_logger
from app.core.config import Env
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge, ChallengeStatus
from app.models.chat_messages import ChatMessage
from app.models.checkup_records import CheckupRecord
from app.models.cheers import Cheer
from app.models.drop_transactions import DropTransaction
from app.models.game_levels import GameLevel
from app.models.gardens import Garden, GardenFruit
from app.models.health_logs import HealthLog
from app.models.health_profiles import HealthProfile
from app.models.llm_usage_logs import LlmUsageLog
from app.models.meals import Meal
from app.models.notification_settings import NotificationSetting
from app.models.pairs import Pair, PairStatus
from app.models.push_subscriptions import PushSubscription
from app.models.recommendation_feedbacks import RecommendationFeedback
from app.models.recommendations import Recommendation
from app.models.risk_predictions import RiskPrediction
from app.models.usage_counts import UsageCount
from app.models.user_consents import UserConsent
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.pair_repository import PairRepository
from app.services import meal_storage
from app.services.challenge_title_rules import title_for
from app.services.deletion_email import deletion_html
from app.services.health_log_rules import KST
from app.services.mail import MailSendError, mask_email, send_mail
from app.services.meal_feedback_rules import as_kst
from app.services.meal_upload import is_uploading
from app.services.pair_challenge_exit import leave_pair_challenges

NOT_FOUND_DETAIL: Final = "삭제 요청을 찾을 수 없어요."
ALREADY_DONE_DETAIL: Final = "이미 처리한 요청이에요."
IN_PROGRESS_DETAIL: Final = "지금 처리하고 있어요. 잠시 뒤 목록을 다시 확인해 주세요."
MAIL_CHECK_DETAIL: Final = "완료 메일이 갔는지 알 수 없어요. 보낸편지함을 확인한 뒤 결과를 골라 주세요."
NOT_MAIL_CHECK_DETAIL: Final = "메일을 확인할 요청이 아니에요. 목록을 다시 확인해 주세요."
ADMIN_ACCOUNT_DETAIL: Final = "관리자 계정이에요. 역할을 회수한 뒤에 지울 수 있어요."
UPLOADING_DETAIL: Final = "계정은 지웠는데 올리는 중인 사진이 있어요. 잠시 뒤 다시 눌러 주세요."
PHOTO_FAILED_DETAIL: Final = "계정은 지웠는데 식단 사진을 지우지 못했어요. 잠시 뒤 다시 눌러 주세요."
MAIL_FAILED_DETAIL: Final = "계정과 사진은 지웠는데 완료 메일을 보내지 못했어요. 잠시 뒤 다시 눌러 주세요."

PROCESSING_TTL: Final = timedelta(minutes=10)  # 처리하던 서버가 꺼져도 이 시간 뒤엔 다시 누를 수 있음

WITHDRAWN_NICKNAME: Final = "탈퇴한 사용자"
UNUSABLE_PASSWORD: Final = "!"  # 어떤 비밀번호로도 맞지 않는 해시
ERASED_BIRTHDAY: Final = date(1900, 1, 1)  # NOT NULL이라 정해진 값으로

# 이 사람의 행을 모두 지우는 표 (라벨, 피드백처럼 딸린 표는 CASCADE로 같이 지워짐)
ERASED_MODELS: Final = (
    RecommendationFeedback,
    Recommendation,
    RiskPrediction,
    HealthProfile,
    CheckupRecord,
    HealthLog,
    Meal,
    ChatMessage,
    DropTransaction,  # 물방울 원장 전체 (가입·챌린지 보상, 쓰기. 12/23 팀장 확정, api.md 8-16)
    UserConsent,
    PushSubscription,
    NotificationSetting,
    Garden,
    GameLevel,
    UsageCount,
)

DONE_MAIL_SUBJECT: Final = "[Pair n Care] 계정 삭제를 마쳤어요"
DONE_MAIL_BODY: Final = """안녕하세요, Pair n Care예요.

요청하신 계정 삭제를 {erased_on}에 마쳤어요. 지운 기록은 되돌릴 수 없어요.

지운 것
- 이메일, 닉네임, 비밀번호, 성별, 생년월일, 지역, 방해 금지 시간 (알아볼 수 없는 값으로 바꾼 것 포함)
- 설문, 검진 수치, 관리 지수, 건강 기록, 식단 기록과 사진, 추천, 챗봇 대화, 짝꿍에게 보낸 응원, 정원, 비밀 열매, 미니게임 레벨
- 동의 기록, 알림 설정, 알림을 받을 브라우저 정보, 물방울 기록, 이용 기록

남는 것
- 챌린지 제목과 체크 기록 (이름은 "탈퇴한 사용자"로 보여요)
- AI 사용량 기록 (질문 내용 없이 사용량과 비용만)

같은 이메일로 언제든 다시 가입할 수 있어요.
그동안 함께해 주셔서 고마워요.
"""


async def alert_team(user_id: int) -> None:
    """메일이 실패해도 요청은 백오피스 목록에 남아 있어서 넘어감 (실패 로그는 send_mail이 남김)."""
    try:
        # 이메일, 닉네임은 메일에 안 적음 (operations.md 1-1, user_id로만 부름)
        await send_mail(
            config.SMTP_USER,
            f"[Pair n Care] 계정 삭제 요청 (user_id {user_id})",
            f"마이 화면에서 계정 삭제를 요청했어요.\n\nuser_id : {user_id}\n처리 : 백오피스 > 삭제 요청",
        )
    except MailSendError:
        pass


class AccountDeletionService:
    async def request(self, user_id: int, background_tasks: BackgroundTasks) -> None:
        """2-9 요청 저장. 처음 요청일 때만 팀 메일로 알림 (다시 눌러도 받은 것으로 답함)."""
        async with in_transaction() as conn:
            # 관리자 지정(14-11)과 같은 users 행을 잠가서 순서를 정함 : 접수가 먼저면 지정이 409, 지정이 먼저면 회수 전까지 삭제 처리가 409
            await User.filter(id=user_id).using_db(conn).select_for_update().get()
            request, is_new = await AccountDeletionRequest.get_or_create(user_id=user_id, using_db=conn)
        if is_new:
            default_logger.info("계정 삭제 요청 : user_id=%s", user_id)
            background_tasks.add_task(alert_team, request.user_id)

    async def summary(self) -> dict[str, int]:
        """14-0 숫자 카드용 : 아직 안 끝난 요청 수."""
        return {"deletion_requests": await AccountDeletionRequest.filter(notified_at__isnull=True).count()}

    async def mail_check_count(self) -> int:
        """14-0 총괄용 : 안 끝난 요청 중 완료 메일이 갔는지 사람이 확인할 것 (14-5의 MAIL_CHECK)."""
        rows = await AccountDeletionRequest.filter(notified_at__isnull=True, mail_started_at__isnull=False)
        return sum(is_mail_unknown(row) for row in rows)

    async def list_requests(self) -> dict[str, Any]:
        """14-5 안 끝난 요청 먼저(오래된 순), 그 뒤에 끝난 요청(최근 순)."""
        # shortcut: 쪽 나누기 없이 전부 줌, 요청이 수백 건이 되면 before_id를 붙일 것
        rows = await AccountDeletionRequest.all().prefetch_related("user").order_by("id")
        waiting = [row for row in rows if row.notified_at is None]
        done = sorted((row for row in rows if row.notified_at), key=lambda row: row.notified_at, reverse=True)
        return {"items": [request_body(row) for row in [*waiting, *done]]}

    async def process(self, request_id: int, admin: User) -> dict[str, Any]:
        """14-6 DB 지우기 → 사진 지우기 → 완료 메일. 중간에 실패하면 다시 눌러 남은 것부터 이어서 함."""
        claimed_at = await self._claim(request_id)
        try:
            request = await self._erase_account(request_id, admin)
            if request.photos_erased_at is None:
                await self._erase_photos(request)
            await self._notify(request, claimed_at)
        finally:
            # 내가 선점한 것만 풂 (오래 걸려 다른 요청이 이어받았으면 그대로 둠)
            await AccountDeletionRequest.filter(id=request_id, processing_started_at=claimed_at).update(
                processing_started_at=None
            )
        await request.refresh_from_db()
        await request.fetch_related("user")
        return request_body(request)

    async def resolve_mail_check(self, request_id: int, was_sent: bool, admin: User) -> dict[str, Any]:
        """14-14 MAIL_CHECK를 사람이 확인한 결과로 끝냄. 갔으면 처리 완료, 안 갔으면 14-6으로 다시 보냄."""
        request = await AccountDeletionRequest.get_or_none(id=request_id)
        if request is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND_DETAIL)
        if request.notified_at is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_DONE_DETAIL)
        if not is_mail_unknown(request):
            raise HTTPException(status.HTTP_409_CONFLICT, NOT_MAIL_CHECK_DETAIL)
        # 내가 읽은 그 발송일 때만 바꿈 : 두 사람이 다르게 골라도 먼저 누른 것만 됨
        mine = AccountDeletionRequest.filter(
            id=request_id, notified_at__isnull=True, mail_started_at=request.mail_started_at
        )
        if was_sent:
            changed = await mine.update(notified_at=datetime.now(KST), notify_email=None)
        else:
            changed = await mine.update(mail_started_at=None)
        if not changed:
            raise HTTPException(status.HTTP_409_CONFLICT, NOT_MAIL_CHECK_DETAIL)
        default_logger.info(
            "삭제 완료 메일 확인 : user_id=%s admin_id=%s was_sent=%s", request.user_id, admin.id, was_sent
        )
        if not was_sent:
            return await self.process(request_id, admin)
        await request.refresh_from_db()
        return request_body(request)

    async def _claim(self, request_id: int) -> datetime:
        """동시에 눌러도 한 요청만 처리하게 조건부 UPDATE로 선점. 못 잡으면 이유에 맞는 404, 409."""
        now = datetime.now(KST)
        claimed = (
            await AccountDeletionRequest.filter(id=request_id, notified_at__isnull=True, mail_started_at__isnull=True)
            .filter(Q(processing_started_at__isnull=True) | Q(processing_started_at__lt=now - PROCESSING_TTL))
            .update(processing_started_at=now)
        )
        if claimed:
            return now
        request = await AccountDeletionRequest.get_or_none(id=request_id)
        if request is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND_DETAIL)
        if request.notified_at is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_DONE_DETAIL)
        detail = MAIL_CHECK_DETAIL if is_mail_unknown(request) else IN_PROGRESS_DETAIL
        raise HTTPException(status.HTTP_409_CONFLICT, detail)

    async def _erase_account(self, request_id: int, admin: User) -> AccountDeletionRequest:
        """한 트랜잭션. 이미 지운 요청이면 건너뛰고 그대로 돌려줌 (사진이나 메일만 다시 하는 경우)."""
        async with in_transaction() as conn:
            request = await AccountDeletionRequest.filter(id=request_id).using_db(conn).select_for_update().get()
            if request.erased_at is not None:
                return request
            # users 행을 먼저 잠금 : 지우는 사이에 올라온 기록이 남지 않게 (api.md 2-8)
            user = await User.filter(id=request.user_id).using_db(conn).select_for_update().get()
            if user.admin_role is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, ADMIN_ACCOUNT_DETAIL)
            now = datetime.now(KST)
            await leave_pairs(user.id, now, conn)
            await leave_group_challenges(user.id, now, conn)
            await erase_rows(user.id, now, conn)
            request.notify_email = user.email
            request.erased_at = now
            request.processed_by_id = admin.id  # type: ignore[attr-defined]
            await request.save(using_db=conn, update_fields=["notify_email", "erased_at", "processed_by_id"])
        default_logger.info("계정 삭제 처리 : user_id=%s admin_id=%s", user.id, admin.id)
        return request

    async def _erase_photos(self, request: AccountDeletionRequest) -> None:
        """커밋한 뒤에 부름. 막기 전에 시작한 업로드가 끝나야 지울 사진이 더 생기지 않음."""
        if await is_uploading(request.user_id):
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, UPLOADING_DETAIL)
        try:
            await run_in_threadpool(meal_storage.delete_user, request.user_id)
        except Exception as error:  # 저장소 오류 종류가 여럿이라 다 잡아 "덜 끝남"으로 남김
            default_logger.warning("삭제 요청 사진 지우기 실패 : user_id=%s %s", request.user_id, type(error).__name__)
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, PHOTO_FAILED_DETAIL) from error
        await AccountDeletionRequest.filter(id=request.id).update(photos_erased_at=datetime.now(KST))

    async def _notify(self, request: AccountDeletionRequest, claimed_at: datetime) -> None:
        assert request.erased_at is not None and request.notify_email is not None  # _erase_account가 채움
        if config.ENV != Env.LOCAL and not config.SMTP_USER:
            # send_mail이 보낸 척만 하고 끝나면 주소가 지워져 다시 보낼 수 없음 → 덜 끝남으로 남김
            default_logger.warning("계정 삭제 완료 메일 못 보냄 (SMTP_USER 없음) : request_id=%s", request.id)
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, MAIL_FAILED_DETAIL)
        mine = AccountDeletionRequest.filter(id=request.id, processing_started_at=claimed_at)
        async with in_transaction() as conn:
            # 저장하는 쪽도 users 행을 잠그고 탈퇴를 확인하지만(active_user.py), 빠뜨린 곳이 있을 때를 대비해 한 번 더 지움
            await User.filter(id=request.user_id).using_db(conn).select_for_update().get()
            await erase_rows(request.user_id, datetime.now(KST), conn)
            if not await mine.using_db(conn).update(mail_started_at=datetime.now(KST)):
                raise HTTPException(status.HTTP_409_CONFLICT, IN_PROGRESS_DETAIL)
        erased_at = as_kst(request.erased_at)
        erased_on = f"{erased_at.year}년 {erased_at.month}월 {erased_at.day}일"
        try:
            await send_mail(
                request.notify_email,
                DONE_MAIL_SUBJECT,
                DONE_MAIL_BODY.format(erased_on=erased_on),
                html=deletion_html(erased_on),
            )
        except MailSendError as error:
            await AccountDeletionRequest.filter(id=request.id).update(mail_started_at=None)
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, MAIL_FAILED_DETAIL) from error
        await AccountDeletionRequest.filter(id=request.id).update(notify_email=None, notified_at=datetime.now(KST))


async def erase_rows(user_id: int, now: datetime, conn: BaseDBAsyncClient) -> None:
    """본인 기록을 지우고 계정을 가림. 여러 번 불러도 괜찮음. users 행을 잠근 뒤에 부를 것."""
    meal_ids = await Meal.filter(user_id=user_id).using_db(conn).values_list("id", flat=True)
    # users 행이 남아 SET_NULL이 안 돌고 meal_id는 외래키가 아님 → 직접 끊음 (사용량과 비용은 남김)
    await (
        LlmUsageLog.filter(Q(user_id=user_id) | Q(meal_id__in=list(meal_ids)))
        .using_db(conn)
        .update(user_id=None, recommendation_id=None, meal_id=None)
    )
    for model in ERASED_MODELS:
        await model.filter(user_id=user_id).using_db(conn).delete()
    # 본인이 쓴 응원만. 받은 응원은 짝꿍이 쓴 것이라 남김 (12/23 지연)
    await Cheer.filter(from_user_id=user_id).using_db(conn).delete()
    # 짝꿍과 한 행에 있어서 짝꿍이 숨긴 것도 같이 지워짐 (짝꿍이 끊겨 더는 안 보임)
    pair_ids = (
        await Pair.filter(Q(requester_id=user_id) | Q(partner_id=user_id)).using_db(conn).values_list("id", flat=True)
    )
    await GardenFruit.filter(pair_id__in=list(pair_ids)).using_db(conn).delete()
    await (
        User.filter(id=user_id)
        .using_db(conn)
        .update(
            is_active=False,
            email=f"deleted_{user_id}@invalid",
            nickname=WITHDRAWN_NICKNAME,
            hashed_password=UNUSABLE_PASSWORD,
            gender=None,
            birthday=ERASED_BIRTHDAY,
            region=None,
            quiet_start=None,
            quiet_end=None,
            updated_at=now,
        )
    )


async def leave_pairs(user_id: int, now: datetime, conn: BaseDBAsyncClient) -> None:
    """모든 짝꿍, 보낸 초대, 받은 이메일 초대를 8-6 끊기와 같이 처리. 1:1 챌린지는 상대가 "종료 / 혼자 계속"을 고름."""
    pairs = (
        await Pair.filter(Q(requester_id=user_id) | Q(partner_id=user_id) | Q(invitee_user_id=user_id))
        .exclude(status=PairStatus.ENDED)
        .using_db(conn)
        .select_for_update()
        .order_by("id")
    )
    for pair in pairs:
        await PairRepository().end_pair(pair.id, now, conn)
        if pair.status == PairStatus.ACCEPTED:
            await leave_pair_challenges(pair.id, user_id, now, conn)


async def leave_group_challenges(user_id: int, now: datetime, conn: BaseDBAsyncClient) -> None:
    """진행 중 1:N 챌린지에서 나감. 호스트였으면 먼저 들어온 사람에게 넘기고, 남은 사람이 없으면 끝냄 (api.md 8-8)."""
    repo = ChallengeRepository()
    joined_ids = (
        await ChallengeParticipant.filter(user_id=user_id)
        .exclude(status=ParticipantStatus.LEFT)
        .using_db(conn)
        .values_list("challenge_id", flat=True)
    )
    challenges = (
        await Challenge.filter(id__in=list(joined_ids), pair_id__isnull=True, status=ChallengeStatus.ACTIVE)
        .filter(Q(ends_on__isnull=True) | Q(ends_on__gte=now.date()))
        .using_db(conn)
        .select_for_update()
        .order_by("id")
    )
    for challenge in challenges:
        participants = await repo.lock_participants(challenge.id, conn)
        mine = next(p for p in participants if p.user_id == user_id)
        others = [p for p in participants if p.user_id != user_id and p.status != ParticipantStatus.LEFT]
        if not others:
            continue  # 혼자 하는 챌린지는 다른 사람에게 안 보임
        await repo.mark_left(mine.id, now, conn)
        if challenge.created_by_id != user_id:
            continue
        joined = [p for p in others if p.status == ParticipantStatus.JOINED]
        if joined:
            heir = min(joined, key=lambda p: (p.joined_at is None, p.joined_at or now, p.id))
            await challenge.fetch_related("challenge_template", using_db=conn)
            title = title_for(challenge, heir.user_id)  # 넘겨받는 사람에게 보이던 제목 그대로
            await (
                Challenge.filter(id=challenge.id)
                .using_db(conn)
                .update(created_by_id=heir.user_id, title=title, updated_at=now)
            )
        else:
            await repo.end_challenge(challenge.id, now, conn)


def is_mail_unknown(request: AccountDeletionRequest) -> bool:
    """메일을 보내기 시작했는데 끝났다는 기록이 없고, 처리 중인 요청도 없음 (메일 직후 DB 오류나 서버 종료)."""
    if request.mail_started_at is None or request.notified_at is not None:
        return False
    started_at = request.processing_started_at
    return started_at is None or as_kst(started_at) < datetime.now(KST) - PROCESSING_TTL


def request_body(request: AccountDeletionRequest) -> dict[str, Any]:
    """14-5, 14-6, 14-14 한 줄. 이메일은 가려서 주고, 지운 뒤에는 보낸편지함을 찾아야 하는 MAIL_CHECK만 줌."""
    masked_email = None
    if request.erased_at is None:
        state = "REQUESTED"
        masked_email = mask_email(request.user.email)
    elif request.notified_at is not None:
        state = "DONE"
    else:
        state = "MAIL_CHECK" if is_mail_unknown(request) else "INCOMPLETE"
        if state == "MAIL_CHECK" and request.notify_email:
            masked_email = mask_email(request.notify_email)
    return {
        "id": request.id,
        "user_id": request.user_id,
        "masked_email": masked_email,
        "status": state,
        "requested_at": as_kst(request.created_at).isoformat(),
        "erased_at": as_kst(request.erased_at).isoformat() if request.erased_at else None,
    }
