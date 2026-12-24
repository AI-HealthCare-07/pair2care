"""챌린지 API (docs/api.md 8장)."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response, status
from fastapi.responses import ORJSONResponse

from app.dependencies.security import get_request_user
from app.dtos.challenges import (
    ChallengeCheckRequest,
    ChallengeCreateRequest,
    ChallengeJoinRequest,
    ChallengeLeaveRequest,
    ChallengeView,
    CheerRequest,
)
from app.models.challenges import ChallengeStatus
from app.models.usage_counts import UsageStep
from app.models.users import User
from app.services.challenge_notifications import notify_after_check, notify_cheer, notify_invites
from app.services.challenges import ChallengeService
from app.services.pair_today import PairTodayService
from app.services.usage import UsageService

challenge_router = APIRouter(
    prefix="/challenges",
    tags=["challenges"],
)


@challenge_router.post("", status_code=status.HTTP_201_CREATED)
async def create_challenge(
    data: ChallengeCreateRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    """8-7. 챌린지 생성 (SOLO, PAIR·GROUP은 나와 ACCEPTED 짝꿍만 초대)."""
    created = await service.create(user, data)
    if data.mode == "PAIR":  # 1:1 초대받은 짝꿍에게 푸시 (12-0 PARTNER_ACTIVITY), 응답 뒤에 보냄
        background_tasks.add_task(notify_invites, user.nickname, created["id"], data.invite_user_ids)
    background_tasks.add_task(UsageService().record, user.id, UsageStep.CHALLENGE_CREATED)  # 횟수만 (2-10)
    return created


@challenge_router.get("")
async def list_challenges(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
    status: ChallengeStatus | None = None,
    view: ChallengeView = ChallengeView.ACTIVE,
) -> dict[str, Any]:
    """8-9. 내 챌린지 목록 조회. view 생략은 ACTIVE, 그 밖의 값(소문자 포함)은 422. status 쿼리는 그대로 받음 (#354)."""
    return await service.list_challenges(user, status, view)


@challenge_router.get("/{challenge_id}")
async def get_challenge_detail(
    challenge_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
) -> dict[str, Any]:
    """8-9. 챌린지 상세 조회."""
    return await service.get_detail(user, challenge_id)


@challenge_router.get("/{challenge_id}/progress")
async def get_challenge_progress(
    challenge_id: int,
    week_start: Annotated[date, Query()],
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
) -> dict[str, Any]:
    """8-11. 함께 채운 칸 (JOINED 사람별 min(체크, 목표)의 합 ÷ 목표의 합). week_start는 필수 월요일, 아니면 422. 404"""
    return await service.team_progress(user, challenge_id, week_start)


@challenge_router.post("/{challenge_id}/end")
async def end_challenge(
    challenge_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
) -> dict[str, Any]:
    """8-8. 챌린지 끝내기 (호스트, JOINED가 나 혼자일 때만. 1:1에서 짝꿍이 빠져 고르는 중이면 남은 사람 누구나).
    200이면 상세(8-9)와 같은 본문. 404·403·409"""
    return await service.end(user, challenge_id)


@challenge_router.post("/{challenge_id}/continue-solo")
async def continue_solo_challenge(
    challenge_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
) -> dict[str, Any]:
    """8-8. 1:1에서 짝꿍이 빠진 뒤 혼자 계속 (pair_id를 비움, 고른 사람이 호스트). 200이면 상세(8-9). 404·409"""
    return await service.continue_solo(user, challenge_id)


@challenge_router.post("/{challenge_id}/join")
async def join_challenge(
    challenge_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
    data: ChallengeJoinRequest | None = None,
) -> dict[str, Any]:
    """8-8. 초대 수락 (초대받은 사람). 200이면 상세(8-9)와 같은 본문. 404·409·422"""
    return await service.join(user, challenge_id, data.times_per_week if data is not None else None)


@challenge_router.post("/{challenge_id}/decline", status_code=status.HTTP_204_NO_CONTENT)
async def decline_challenge(
    challenge_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
) -> Response:
    """8-8. 초대 거절 (초대받은 사람) INVITED → LEFT. 204. 404·409"""
    await service.decline(user, challenge_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@challenge_router.post("/{challenge_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
async def leave_challenge(
    challenge_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
    data: ChallengeLeaveRequest | None = None,
) -> Response:
    """8-8. 나가기 (참여자) JOINED → LEFT. 1:N 호스트는 new_owner_user_id(생략하면 먼저 들어온 사람)에게 넘김. 204. 404·409·422"""
    await service.leave(user, challenge_id, data.new_owner_user_id if data is not None else None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@challenge_router.post("/{challenge_id}/checks")
async def check_challenge(
    challenge_id: int,
    data: ChallengeCheckRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
    background_tasks: BackgroundTasks,
) -> ORJSONResponse:
    """8-10. 챌린지 완료 체크. 짝꿍 체크, 이번 주 목표 알림은 응답 뒤에 보냄 (실패해도 체크는 저장됨)."""
    body, created = await service.check(
        user,
        challenge_id,
        data.checked_on,
    )
    background_tasks.add_task(
        notify_after_check,
        user.id,
        user.nickname,
        challenge_id,
        date.fromisoformat(body["checked_on"]),
        body["this_week"],
        created,
    )

    return ORJSONResponse(
        content=body,
        status_code=(status.HTTP_201_CREATED if created else status.HTTP_200_OK),
    )


@challenge_router.delete(
    "/{challenge_id}/checks/{checked_on}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def uncheck_challenge(
    challenge_id: int,
    checked_on: date,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChallengeService, Depends(ChallengeService)],
) -> Response:
    """8-10. 완료 체크 취소."""
    await service.uncheck(user, challenge_id, checked_on)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@challenge_router.get("/{challenge_id}/cheers")
async def get_cheers(
    challenge_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairTodayService, Depends(PairTodayService)],
) -> dict[str, Any]:
    """8-12. 고를 수 있는 응원 말과 오늘 주고받은 응원. 404"""
    return await service.get_cheers(user, challenge_id)


@challenge_router.post("/{challenge_id}/cheers", status_code=status.HTTP_201_CREATED)
async def send_cheer(
    challenge_id: int,
    data: CheerRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairTodayService, Depends(PairTodayService)],
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    """8-12. 짝꿍에게 응원 보내기 (챌린지마다 하루 1번). 푸시는 응답 뒤에. 404·409·422·429"""
    partner_id = await service.cheer(user, challenge_id, data.message)
    background_tasks.add_task(notify_cheer, partner_id, user.nickname, challenge_id, data.message)
    return {"sent_cheer": data.message}
