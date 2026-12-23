"""8장 짝꿍 관계 API (8-2~8-6)."""

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status

from app.dependencies.security import get_request_user
from app.dtos.pairs import PairEndRequest, PairInviteRequest, PairInviteTokenRequest
from app.models.users import User
from app.services.pair_today import PairTodayService
from app.services.pairs import PairListStatus, PairService

pair_router = APIRouter(prefix="/pairs", tags=["pairs"])


@pair_router.post("/invites", status_code=status.HTTP_201_CREATED)
async def create_invite(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
    background_tasks: BackgroundTasks,
    data: PairInviteRequest | None = None,
) -> dict[str, Any]:
    """8-2 짝꿍 초대. 본문 없음·`{}`은 공유 링크(지금 그대로), `email`이 있으면 이메일 초대."""
    if data is None or data.email is None:
        return await service.create_invite(user)
    return await service.create_email_invite(user, str(data.email), background_tasks)


@pair_router.post("/invites/preview")
async def preview_email_invite(
    data: PairInviteTokenRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
) -> dict[str, Any]:
    """8-3b 이메일 초대 미리보기 (메일을 받은 사람만, 토큰은 본문으로)."""
    return await service.preview_email_invite(user, data.token)


@pair_router.post("/invites/accept")
async def accept_email_invite(
    data: PairInviteTokenRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
) -> dict[str, Any]:
    """8-4b 이메일 초대 수락 (메일을 받은 사람만)."""
    return await service.accept_email_invite(user, data.token)


@pair_router.post("/invites/claim", status_code=status.HTTP_204_NO_CONTENT)
async def claim_email_invite(
    data: PairInviteTokenRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
) -> None:
    """8-4c 받은 이메일 초대를 내 계정에 연결 (수락은 아님)."""
    await service.claim_email_invite(user, data.token)


# /invites/{invite_code}보다 먼저 있어야 함 (received가 초대 코드로 잡히지 않게)
@pair_router.get("/invites/received")
async def list_received_invites(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
) -> dict[str, Any]:
    """8-5b 내가 받은 이메일 초대."""
    return await service.list_received_invites(user)


@pair_router.post("/invites/received/{pair_id}/accept")
async def accept_received_invite(
    pair_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
) -> dict[str, Any]:
    """8-4d 내 계정에 연결된 초대 수락."""
    return await service.accept_received_invite(user, pair_id)


@pair_router.get("/invites/{invite_code}", dependencies=[Depends(get_request_user)])
async def preview_invite(
    invite_code: str,
    service: Annotated[PairService, Depends(PairService)],
) -> dict[str, Any]:
    """8-3 초대 미리보기 (로그인 필요, 보낸 사람 닉네임만)."""
    return await service.preview_invite(invite_code)


@pair_router.post("/invites/{invite_code}/accept")
async def accept_invite(
    invite_code: str,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
) -> dict[str, Any]:
    """8-4 초대 수락."""
    return await service.accept_invite(user, invite_code)


@pair_router.get("")
async def list_pairs(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
    pair_status: Annotated[PairListStatus, Query(alias="status")] = "ACCEPTED",
) -> dict[str, Any]:
    """8-5 내 짝꿍(ACCEPTED, 기본) 또는 내가 보낸 초대(PENDING). 그 밖의 status는 422."""
    return await service.list_pairs(user, pair_status)


@pair_router.get("/today")
async def get_pair_today(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairTodayService, Depends(PairTodayService)],
) -> dict[str, Any]:
    """8-5c 홈 짝꿍 카드 (짝꿍, 함께하는 챌린지 하나, 오늘 했는지, 응원)."""
    return await service.today(user)


@pair_router.post("/{pair_id}/end")
async def end_pair(
    pair_id: int,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[PairService, Depends(PairService)],
    data: PairEndRequest | None = None,
) -> dict[str, Any]:
    """8-6 보낸 초대 취소·짝꿍 끊기. 화면에서 본 상태(expected_status)를 보냈는데 지금 상태와 다르면 409.

    본문이 없거나 expected_status가 없으면 옛 동작 (배포 전에 열어 둔 화면 호환, 12/10 팀장님).
    """
    return await service.end_pair(user, pair_id, data.expected_status if data is not None else None)
