"""8-6 짝꿍 끊기 → 진행 중 1:1 챌린지에서 끊은 사람 빼기 (api.md 8-6, 8-8 "남은 사람이 고르기").

짝꿍 끊기(8-6)가 짝꿍 행을 잠근 같은 트랜잭션에서 부름. 2-8 탈퇴도 명세상 같은 처리라 이 함수를 그대로 쓰게 둠
(탈퇴 연동은 아직 안 함). app.services.challenges는 app.services.pairs를 불러서, 거꾸로 부르지 않게 따로 둠.
"""

from datetime import datetime

from tortoise import BaseDBAsyncClient

from app.repositories.challenge_repository import ChallengeRepository
from app.services.challenge_rules import leaves_on_pair_end


async def leave_pair_challenges(pair_id: int, leaver_id: int, now: datetime, conn: BaseDBAsyncClient) -> None:
    """이 짝꿍 관계의 진행 중 1:1 챌린지에서 끊은 사람을 LEFT로 (참여 행·체크·pair_id는 남김).

    잠금 순서 : (부르는 쪽이 잡은) pairs 행 → challenges 행 id 순 → 참여 행. 참여 행은 FOR UPDATE로 최신 값을 읽어서
    그사이 커밋된 수락(join)도 봄. 남은 사람은 decision_required로 "종료 / 혼자 계속"을 고름.
    GROUP(pair_id 없음)과 남은 JOINED가 0명이 되는 경우는 정책 확인 전이라 바꾸지 않음
    """
    repo = ChallengeRepository()
    for challenge_id in await repo.lock_running_pair_challenges(pair_id, now.date(), conn):
        participants = await repo.lock_participants(challenge_id, conn)
        leaver = next((p for p in participants if p.user_id == leaver_id), None)
        if leaver is None:
            continue
        other_statuses = [p.status for p in participants if p.user_id != leaver_id]
        if leaves_on_pair_end(leaver.status, other_statuses):
            await repo.mark_left(leaver.id, now, conn)
