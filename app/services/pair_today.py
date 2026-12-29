"""홈 짝꿍 카드 (api.md 8-5c)와 짝꿍 응원 (8-12). 1:1 챌린지만 봄.

짝꿍에게는 닉네임, 오늘 했는지, 함께 채운 칸, 응원 글만 보임 (REQ-PAIR-003, 건강 정보 없음).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final

from fastapi import HTTPException, status
from tortoise.transactions import in_transaction

from app.core import default_logger as logger
from app.core.exceptions import AppError, ErrorCode
from app.dtos.challenges import ChallengeView
from app.models.challenge_participants import ChallengeParticipant, ParticipantStatus
from app.models.challenges import Challenge
from app.models.pairs import PairStatus
from app.models.users import User
from app.repositories.challenge_repository import ChallengeRepository
from app.repositories.cheer_repository import CheerRepository
from app.repositories.pair_repository import PairRepository
from app.services.challenge_progress import week_progress
from app.services.challenge_rules import ALREADY_ENDED_DETAIL, challenge_view
from app.services.challenge_title_rules import title_for
from app.services.cheer_texts import cheer_options
from app.services.crisis_notice import crisis_notice_for
from app.services.dashboard_rules import monday_of
from shared.tasks import KST

NOT_FOUND_DETAIL: Final = "챌린지를 찾을 수 없어요."
PARTNER_NOT_JOINED_DETAIL: Final = "짝꿍과 함께하는 챌린지에서만 응원을 보낼 수 있어요."
ALREADY_SENT_DETAIL: Final = "오늘은 이미 응원을 보냈어요."
CRISIS_CHEER_DETAIL: Final = "이 글은 짝꿍에게 보내지 않았어요."


@dataclass(frozen=True)
class Together:
    """둘 다 참여 중인 챌린지의 오늘 모습."""

    challenge: Challenge
    filled: int
    total: int
    i_checked: bool
    partner_checked: bool
    sent: str | None
    received: str | None  # 오늘 받은 말, 없으면 어제 받은 말 (밤에 온 응원을 다음 날 열어도 보이게)
    received_today: bool

    @property
    def is_received_yesterday(self) -> bool:
        return self.received is not None and not self.received_today

    @property
    def options(self) -> list[str]:
        return cheer_options(self.i_checked, self.partner_checked, self.filled, self.total)


class PairTodayService:
    def __init__(self) -> None:
        self._challenges = ChallengeRepository()
        self._cheers = CheerRepository()

    async def today(self, user: User) -> dict[str, Any]:
        """8-5c 카드 하나에 필요한 것. 초대받음 → 함께 → 답 기다림 → 챌린지 없음 → 짝꿍 없음 순으로 먼저 맞는 것."""
        today = datetime.now(KST).date()
        pairs = await PairRepository().list_accepted(user.id)
        if not pairs:
            return card("NO_PAIR")
        partners = {
            pair["id"]: (
                {"user_id": pair["partner_id"], "nickname": pair["partner_nickname"]}
                if pair["requester_id"] == user.id
                else {"user_id": pair["requester_id"], "nickname": pair["requester_nickname"]}
            )
            for pair in pairs
        }
        challenges = await self._challenges.list_running_by_pairs(list(partners), today)
        members = await self._challenges.list_participants_by_challenge([challenge.id for challenge in challenges])
        by_state: dict[tuple[str, str], list[Challenge]] = {}  # (내 상태, 짝꿍 상태), 최근에 만든 것 먼저
        for challenge in challenges:
            statuses = {member.user_id: str(member.status) for member in members[challenge.id]}
            partner_id = partners[challenge.pair_id]["user_id"] if challenge.pair_id is not None else 0
            key = (statuses.get(user.id, ""), statuses.get(partner_id, ""))
            by_state.setdefault(key, []).append(challenge)

        invited = by_state.get((ParticipantStatus.INVITED, ParticipantStatus.JOINED))
        together = by_state.get((ParticipantStatus.JOINED, ParticipantStatus.JOINED))
        waiting = by_state.get((ParticipantStatus.JOINED, ParticipantStatus.INVITED))
        if not invited and together:
            views = await self._together(together, members, user.id, today)
            # max는 같으면 앞의 것 → 오늘 응원받은 것, 짝꿍이 오늘 한 것, 어제 응원받은 것, 최근에 만든 것 순
            best = max(views, key=lambda view: (view.received_today, view.partner_checked, view.received is not None))
            return card(
                "TOGETHER",
                partner=partners[best.challenge.pair_id],
                challenge=challenge_item(best.challenge, user.id, best.filled, best.total),
                i_checked_today=best.i_checked,
                partner_checked_today=best.partner_checked,
                cheer_options=best.options,
                sent_cheer=best.sent,
                received_cheer=best.received,
                is_received_yesterday=best.is_received_yesterday,
            )
        only = invited or waiting
        if only:
            return card(
                "INVITED" if invited else "WAITING",
                partner=partners[only[0].pair_id],
                challenge=challenge_item(only[0], user.id),
            )
        return card("NO_CHALLENGE", partner=partners[pairs[0]["id"]])  # 최근에 맺은 짝꿍

    async def get_cheers(self, user: User, challenge_id: int) -> dict[str, Any]:
        """8-12 상세 화면의 응원 부분. 내가 JOINED가 아니면 404, 지금 보낼 수 없는 챌린지면 고를 말이 빈 목록."""
        today = datetime.now(KST).date()
        found = await self._challenges.get_for_user(challenge_id, user.id)
        if found is None or found[1].status != ParticipantStatus.JOINED:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
        challenge: Challenge = found[0]
        members = await self._challenges.list_participants_by_challenge([challenge_id])
        pair_statuses = await self._challenges.get_pair_statuses([challenge.pair_id] if challenge.pair_id else [])
        view = (await self._together([challenge], members, user.id, today))[0]
        statuses = {member.user_id: member.status for member in members[challenge_id]}
        can_cheer = cheer_rejection(challenge, user.id, statuses, pair_statuses, today) is None
        return {
            "cheer_options": view.options if can_cheer else [],
            "sent_cheer": view.sent,
            "received_cheer": view.received,
            "is_received_yesterday": view.is_received_yesterday,
        }

    async def cheer(self, user: User, challenge_id: int, message: str) -> int:
        """8-12 응원 저장 → 받는 짝꿍 id. 순서 : 위기 표현 422 → 404 → 409 → 오늘 이미 보냄 429.

        위기 표현은 다른 거절보다 먼저 봐서 상담 안내가 늘 나가게. crisis_notice.py의 "글은 저장"과 달리
        응원은 짝꿍에게 가는 글이라 저장도 하지 않음 (REQ-NFR-015 "짝꿍에게 공유하지 않음", 챌린지 제목 8-7과 같음).
        """
        notice = crisis_notice_for(message)
        if notice is not None:
            logger.info("위기 표현 안내 1건 (짝꿍 응원)")  # 내용은 남기지 않음
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=CRISIS_CHEER_DETAIL,
                code=ErrorCode.CRISIS_CHEER,
                extra={"crisis_notice": notice},
            )
        async with in_transaction() as conn:  # 챌린지 행 잠금으로 두 번 누르기, 끊기, 끝내기와 한 줄로 섬
            challenge = await self._challenges.lock_challenge(challenge_id, conn)
            today = datetime.now(KST).date()  # 잠금을 기다리는 동안 자정을 넘을 수 있어서 잠근 뒤에
            statuses = await self._challenges.list_participant_statuses(challenge_id, conn)
            if challenge is None or statuses.get(user.id) != ParticipantStatus.JOINED:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
            pair_statuses = await self._challenges.get_pair_statuses(
                [challenge.pair_id] if challenge.pair_id else [], conn
            )
            rejection = cheer_rejection(challenge, user.id, statuses, pair_statuses, today)
            if rejection is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=rejection)
            if await self._cheers.has_sent(challenge_id, user.id, today, conn):
                raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=ALREADY_SENT_DETAIL)
            partner_id = next(user_id for user_id in statuses if user_id != user.id)
            await self._cheers.create(
                challenge_id=challenge_id,
                from_user_id=user.id,
                to_user_id=partner_id,
                message=message,
                sent_on=today,
                using_db=conn,
            )
        return partner_id

    async def _together(
        self,
        challenges: list[Challenge],
        members: dict[int, list[ChallengeParticipant]],
        user_id: int,
        today: date,
    ) -> list[Together]:
        """챌린지마다 이번 주 함께 채운 칸(8-11과 같은 계산), 오늘 체크, 응원. 쿼리는 챌린지 수와 상관없이 2번."""
        ids = [challenge.id for challenge in challenges]
        week_start = monday_of(today)
        checks = await self._challenges.checked_dates_by_member(ids, week_start, week_start + timedelta(days=7))
        yesterday = today - timedelta(days=1)
        cheers = await self._cheers.list_on(ids, [today, yesterday])
        views = []
        for challenge in challenges:
            filled = total = 0
            i_checked = partner_checked = False
            sent = received = None
            received_today = False
            for member in members[challenge.id]:
                cheer = cheers.get((challenge.id, member.user_id, today))
                if member.user_id == user_id:
                    sent = cheer
                else:  # 짝꿍이 보낸 뒤 나갔어도 받은 말은 남김
                    received = cheer or cheers.get((challenge.id, member.user_id, yesterday))
                    received_today = cheer is not None
                if member.status != ParticipantStatus.JOINED:
                    continue
                dates = checks.get((challenge.id, member.user_id), [])
                target = member.times_per_week if member.times_per_week is not None else challenge.times_per_week
                filled += week_progress(dates, week_start, target)[1]
                total += target
                if member.user_id == user_id:
                    i_checked = today in dates
                else:
                    partner_checked = today in dates
            views.append(Together(challenge, filled, total, i_checked, partner_checked, sent, received, received_today))
        return views


def cheer_rejection(
    challenge: Challenge,
    user_id: int,
    statuses: dict[int, ParticipantStatus],
    pair_statuses: dict[int, PairStatus],
    today: date,
) -> str | None:
    """지금 응원을 보낼 수 없는 이유(409 문구). 끝남 → 1:1이 아니거나 짝꿍이 참여 중이 아님. 보낼 수 있으면 None."""
    if challenge_view(challenge.status, challenge.ends_on, today) != ChallengeView.ACTIVE:
        return ALREADY_ENDED_DETAIL
    is_pair = challenge.pair_id is not None and pair_statuses.get(challenge.pair_id) == PairStatus.ACCEPTED
    others = [member_status for member_id, member_status in statuses.items() if member_id != user_id]
    return None if is_pair and others == [ParticipantStatus.JOINED] else PARTNER_NOT_JOINED_DETAIL


def challenge_item(
    challenge: Challenge, user_id: int, filled: int | None = None, total: int | None = None
) -> dict[str, Any]:
    return {"id": challenge.id, "title": title_for(challenge, user_id), "filled": filled, "total": total}


def card(state: str, **values: Any) -> dict[str, Any]:
    """8-5c 응답. 해당 없는 값은 null, 고를 말은 빈 목록."""
    return {
        "state": state,
        "partner": None,
        "challenge": None,
        "i_checked_today": None,
        "partner_checked_today": None,
        "cheer_options": [],
        "sent_cheer": None,
        "received_cheer": None,
        "is_received_yesterday": False,
        **values,
    }
