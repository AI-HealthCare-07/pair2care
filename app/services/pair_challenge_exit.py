"""8-6 짝꿍 끊기 → 진행 중 1:1 챌린지에서 끊은 사람 빼기, 함께 있는 1:N 챌린지 정리 (api.md 8-6, 8-8).

짝꿍 끊기(8-6)가 짝꿍 행을 잠근 같은 트랜잭션에서 부름. 계정 삭제(2-8)는 1:1만 이 모듈을 쓰고 1:N은 자기 처리
(account_deletion.leave_group_challenges)를 그대로 씀. app.services.challenges는 app.services.pairs를 불러서, 거꾸로 부르지 않게 따로 둠.
"""

from datetime import datetime

from tortoise import BaseDBAsyncClient

from app.dtos.challenges import ChallengeView
from app.models.challenge_participants import ParticipantStatus
from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenge_rules import (
    challenge_view,
    default_next_host,
    group_leaver_on_pair_end,
    leaves_on_pair_end,
    next_host_candidates,
)
from app.services.challenge_title_rules import title_for
from app.services.health_log_rules import KST


async def leave_pair_challenges(pair_id: int, leaver_id: int, now: datetime, conn: BaseDBAsyncClient) -> None:
    """이 짝꿍 관계의 진행 중 1:1 챌린지에서 끊은 사람을 LEFT로 (참여 행·체크·pair_id는 남김).

    잠금 순서 : (부르는 쪽이 잡은) pairs 행 → challenges 행 id 순 → 참여 행. 참여 행은 FOR UPDATE로 최신 값을 읽어서
    그사이 커밋된 수락(join)도 봄. 남은 사람은 decision_required로 "종료 / 혼자 계속"을 고름.
    now(부르는 쪽이 짝꿍 행을 잠근 뒤 읽은 시각)로 후보를 고르고, 챌린지 행 잠금을 얻은 뒤 KST 시각을 다시 읽어
    챌린지마다 진행 중인지 다시 봄 : 잠금을 기다리는 동안 자정을 넘어 종료일이 지났으면 참여 상태를 바꾸지 않음.
    GROUP(pair_id 없음)은 leave_shared_group_challenges가 따로 봄. 남은 JOINED가 0명이 되는 경우는 정책 확인 전이라 바꾸지 않음
    """
    repo = ChallengeRepository()
    challenges = await repo.lock_running_pair_challenges(pair_id, now.date(), conn)
    if not challenges:
        return
    locked_at = datetime.now(KST)  # 챌린지 행 잠금을 얻은 뒤의 시각
    for challenge in challenges:
        if challenge_view(challenge.status, challenge.ends_on, locked_at.date()) != ChallengeView.ACTIVE:
            continue
        participants = await repo.lock_participants(challenge.id, conn)
        leaver = next((p for p in participants if p.user_id == leaver_id), None)
        if leaver is None:
            continue
        other_statuses = [p.status for p in participants if p.user_id != leaver_id]
        if leaves_on_pair_end(leaver.status, other_statuses):
            await repo.mark_left(leaver.id, locked_at, conn)


async def leave_shared_group_challenges(
    requester_id: int, other_id: int, now: datetime, conn: BaseDBAsyncClient
) -> None:
    """8-6 짝꿍 끊기 → 두 사람이 함께 있는 진행 중 1:N 챌린지 정리 (12/24 팀장 확정, 계정 삭제는 부르지 않음).

    둘 다 JOINED면 끊은 사람만 LEFT(호스트였으면 남은 JOINED 중 먼저 들어온 사람에게 넘김), 한쪽만 INVITED면 그 초대만 LEFT.
    잠금 순서 : (부르는 쪽이 잡은) pairs 행 → 1:1 챌린지 행 → 이 1:N 챌린지 행 id 순 → 참여 행 FOR UPDATE (그사이 커밋된
    수락·나가기도 봄). 호스트는 잠근 챌린지 행의 created_by로 봄 (그사이 커밋된 호스트 넘기기도 반영된 최신 값).
    자정 경계는 1:1과 같이 잠금 뒤 시각으로 다시 봄
    """
    repo = ChallengeRepository()
    challenges = await repo.lock_running_shared_group_challenges(requester_id, other_id, now.date(), conn)
    if not challenges:
        return
    locked_at = datetime.now(KST)  # 챌린지 행 잠금을 얻은 뒤의 시각
    for challenge in challenges:
        if challenge_view(challenge.status, challenge.ends_on, locked_at.date()) != ChallengeView.ACTIVE:
            continue
        participants = await repo.lock_participants(challenge.id, conn)
        by_user = {p.user_id: p for p in participants}
        requester, other = by_user.get(requester_id), by_user.get(other_id)
        if requester is None or other is None:
            continue
        leaver_id = group_leaver_on_pair_end(requester_id, requester.status, other_id, other.status)
        if leaver_id is None:
            continue
        leaver = by_user[leaver_id]
        await repo.mark_left(leaver.id, locked_at, conn)
        if leaver.status == ParticipantStatus.JOINED and challenge.created_by_id == leaver_id:
            heir_id = default_next_host(next_host_candidates(participants, leaver_id))
            if heir_id is not None:  # 둘 다 JOINED일 때만 호스트가 빠지므로 상대가 늘 후보에 있음
                await repo.load_template(challenge, conn)
                await repo.transfer_owner(challenge.id, heir_id, title_for(challenge, heir_id), locked_at, conn)
