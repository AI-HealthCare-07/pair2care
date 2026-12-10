"""짝꿍 API 동시 요청 (api.md 8-2~8-6). 요청마다 다른 DB 연결·트랜잭션이어야 행 잠금이 실제로 걸림.

`TestCase`는 테스트 하나를 연결 1개의 트랜잭션으로 감싸서(안쪽은 SAVEPOINT) 동시 요청끼리 잠금이 안 걸림
→ `TruncationTestCase` (선례 test_recommendation_feedback.py).
"""

import asyncio
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise import BaseDBAsyncClient
from tortoise.contrib.test import TruncationTestCase
from tortoise.exceptions import IntegrityError

from app.main import app
from app.models.pairs import Pair, PairStatus
from app.models.users import User
from app.repositories.pair_repository import PairRepository
from app.services.health_log_rules import KST
from app.services.meal_feedback_rules import as_kst
from app.services.pairs import INVITE_TTL, MAX_VALID_INVITES, now_kst
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

INVITES_URL = "/api/v1/pairs/invites"
OVERLAP_WAIT_SECONDS = 0.5  # 다른 요청이 같은 지점에 오기를 기다리는 최대 시간
ENTER_WAIT_SECONDS = 5  # 다른 요청이 잠금 시도 직전까지 오기를 기다리는 최대 시간 (보통 즉시 옴, 멈춤 방지용)
HOLD_SECONDS = 0.2  # 잠금을 쥔 채 잠깐 버텨서 다른 요청의 SELECT ... FOR UPDATE가 DB에서 막히게 함
INVITE_USED = "이미 사용된 초대예요."
ALREADY_PAIRED = "이미 짝꿍이에요."
PAIRS_URL = "/api/v1/pairs"


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


class TestPairConcurrency(TruncationTestCase):
    async def login(self, client: AsyncClient, email: str) -> User:
        await client.post("/api/v1/auth/signup", json=make_signup_data(email))
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return await User.get(email=email)

    async def test_concurrent_invites_keep_limit(self) -> None:
        """유효 초대 4개에서 동시에 2번 → 201 하나·409 하나, 유효 PENDING 정확히 5개.

        세기 직후 두 요청이 서로를 최대 0.5초 기다리게 해서 순서에 운이 끼지 않게 함
        - 잠금이 있으면: 뒤 요청은 MySQL 잠금에서 막혀 못 옴 → 앞 요청이 기다림 끝에 만들고 커밋 → 뒤 요청은 5개로 셈
        - 잠금이 없으면: 둘 다 4개로 세고 둘 다 만듦 → 6개 (이 테스트가 실패)
        """
        counts: list[int] = []
        both_counted = asyncio.Event()
        count_valid_invites = PairRepository.count_valid_invites

        async def count_then_wait(
            repository: PairRepository, requester_id: int, created_after: datetime, using_db: BaseDBAsyncClient
        ) -> int:
            valid_count = await count_valid_invites(repository, requester_id, created_after, using_db)
            counts.append(valid_count)
            if len(counts) == 2:
                both_counted.set()
            try:
                await asyncio.wait_for(both_counted.wait(), OVERLAP_WAIT_SECONDS)
            except TimeoutError:
                pass
            return valid_count

        async with new_client() as client:
            me = await self.login(client, "pair-race@example.com")
            for index in range(MAX_VALID_INVITES - 1):
                await Pair.create(requester=me, invite_code=f"race-{index}", status=PairStatus.PENDING)

            with patch.object(PairRepository, "count_valid_invites", count_then_wait):
                responses = await asyncio.gather(client.post(INVITES_URL), client.post(INVITES_URL))

        assert sorted(response.status_code for response in responses) == [
            status.HTTP_201_CREATED,
            status.HTTP_409_CONFLICT,
        ]
        assert sorted(counts) == [MAX_VALID_INVITES - 1, MAX_VALID_INVITES]  # 뒤 요청은 앞 요청의 커밋을 보고 셈
        valid_pending = await Pair.filter(
            requester_id=me.id, status=PairStatus.PENDING, created_at__gt=now_kst() - INVITE_TTL
        ).count()
        assert valid_pending == MAX_VALID_INVITES

    async def test_concurrent_accepts_of_same_invite(self) -> None:
        """A의 초대 하나를 B·C가 동시에 수락 → 200 하나·409 하나, Pair는 1행 ACCEPTED (성공한 쪽 값 그대로).

        먼저 잠근 쪽은 다른 요청이 잠금 시도 직전까지 올 때까지 기다린 뒤 갱신해서 겹침을 보장함
        (다른 요청이 첫 잠금 전에 오든 뒤에 오든 같음)
        - 잠금이 있으면: 뒤 요청은 앞 요청이 커밋할 때까지 막혀 있다가 ACCEPTED를 읽고 409
        - 잠금이 없으면: 둘 다 PENDING을 읽고 둘 다 수락 → 200 둘, 뒤 요청이 partner를 덮어씀 (이 테스트가 실패)
        """
        timeline: list[tuple[str, Any]] = []
        both_entered = asyncio.Event()
        lock_invite = PairRepository.lock_invite
        accept_invite = PairRepository.accept_invite

        async def lock_after_both_enter(
            repository: PairRepository, invite_code: str, using_db: BaseDBAsyncClient
        ) -> dict[str, Any] | None:
            timeline.append(("enter", None))
            if sum(event == "enter" for event, _ in timeline) == 2:
                both_entered.set()
            invite = await lock_invite(repository, invite_code, using_db)
            timeline.append(("locked", None if invite is None else invite["status"]))
            if sum(event == "locked" for event, _ in timeline) == 1:  # 먼저 잠근 쪽
                await asyncio.wait_for(both_entered.wait(), ENTER_WAIT_SECONDS)
                await asyncio.sleep(HOLD_SECONDS)
            return invite

        async def accept_and_record(repository: PairRepository, pair_id: int, partner_id: int, *args: Any) -> None:
            await accept_invite(repository, pair_id, partner_id, *args)
            timeline.append(("updated", partner_id))

        async with new_client() as a_client, new_client() as b_client, new_client() as c_client:
            await self.login(a_client, "pair-race-a@example.com")
            b_user = await self.login(b_client, "pair-race-b@example.com")
            c_user = await self.login(c_client, "pair-race-c@example.com")
            created = (await a_client.post(INVITES_URL)).json()
            accept_url = f"{INVITES_URL}/{created['invite_code']}/accept"

            with (
                patch.object(PairRepository, "lock_invite", lock_after_both_enter),
                patch.object(PairRepository, "accept_invite", accept_and_record),
            ):
                b_response, c_response = await asyncio.gather(b_client.post(accept_url), c_client.post(accept_url))

        # 도착 순서(enter와 첫 locked의 앞뒤)는 따지지 않음. 꼭 필요한 순서만 봄:
        # 두 요청 모두 갱신 전에 잠금을 시도했고, 갱신은 한 번, 첫 잠금은 PENDING·갱신 뒤의 두 번째 잠금은 ACCEPTED
        events = [event for event, _ in timeline]
        assert sorted(events) == ["enter", "enter", "locked", "locked", "updated"]
        updated_index = events.index("updated")
        enter_indexes = [index for index, event in enumerate(events) if event == "enter"]
        locks = [(index, value) for index, (event, value) in enumerate(timeline) if event == "locked"]
        assert max(enter_indexes) < updated_index
        assert locks[0][0] < updated_index < locks[1][0]
        assert [value for _, value in locks] == [PairStatus.PENDING, PairStatus.ACCEPTED]

        responses = {b_user.id: b_response, c_user.id: c_response}
        assert sorted(response.status_code for response in responses.values()) == [
            status.HTTP_200_OK,
            status.HTTP_409_CONFLICT,
        ]
        winner_id = timeline[updated_index][1]
        loser_id = c_user.id if winner_id == b_user.id else b_user.id
        assert responses[winner_id].status_code == status.HTTP_200_OK
        assert responses[loser_id].json() == {"detail": INVITE_USED}

        rows = await Pair.all().values()
        assert len(rows) == 1
        saved = rows[0]
        requester_id = saved["requester_id"]
        assert saved["id"] == created["pair_id"]
        assert saved["status"] == PairStatus.ACCEPTED
        assert saved["partner_id"] == winner_id
        assert saved["pair_key"] == ":".join(str(user_id) for user_id in sorted((requester_id, winner_id)))
        assert as_kst(saved["accepted_at"]).isoformat() == responses[winner_id].json()["accepted_at"]

    async def test_concurrent_mutual_accepts(self) -> None:
        """A→B 초대와 B→A 초대를 동시에 수락 → 200 하나·409 "이미 짝꿍이에요." 하나 (pair_key UNIQUE가 막음).

        두 요청은 서로 다른 초대 행을 잠가서 행 잠금으로는 안 막힘. 둘 다 갱신 직전까지 온 뒤 동시에 갱신하고,
        먼저 갱신한 쪽은 커밋 전에 잠깐 버팀 → 뒤 요청의 갱신은 같은 pair_key 인덱스 항목에서 막혔다가
        앞 요청이 커밋하면 MySQL 1062 중복 → 트랜잭션 롤백·409. 실패한 초대는 PENDING 값 그대로.
        """
        timeline: list[tuple[str, int]] = []
        both_ready = asyncio.Event()
        accept_invite = PairRepository.accept_invite

        async def accept_together(repository: PairRepository, pair_id: int, partner_id: int, *args: Any) -> None:
            timeline.append(("ready", partner_id))
            if sum(event == "ready" for event, _ in timeline) == 2:
                both_ready.set()
            await asyncio.wait_for(both_ready.wait(), ENTER_WAIT_SECONDS)
            try:
                await accept_invite(repository, pair_id, partner_id, *args)
            except IntegrityError:
                timeline.append(("conflict", partner_id))
                raise
            timeline.append(("updated", partner_id))
            await asyncio.sleep(HOLD_SECONDS)  # 커밋 전 버팀 (뒤 요청이 인덱스 항목에서 막히게)

        async with new_client() as a_client, new_client() as b_client:
            a_user = await self.login(a_client, "pair-mutual-a@example.com")
            b_user = await self.login(b_client, "pair-mutual-b@example.com")
            a_invite = (await a_client.post(INVITES_URL)).json()
            b_invite = (await b_client.post(INVITES_URL)).json()
            before = {row["id"]: row for row in await Pair.all().values()}

            with patch.object(PairRepository, "accept_invite", accept_together):
                a_response, b_response = await asyncio.gather(
                    a_client.post(f"{INVITES_URL}/{b_invite['invite_code']}/accept"),  # A가 B의 초대 수락
                    b_client.post(f"{INVITES_URL}/{a_invite['invite_code']}/accept"),  # B가 A의 초대 수락
                )
            a_list = (await a_client.get(PAIRS_URL)).json()
            b_list = (await b_client.get(PAIRS_URL)).json()

        # 둘 다 갱신 직전까지 온 뒤 한쪽만 갱신, 다른 쪽은 갱신 뒤에야 충돌을 받음 (데드락 등 다른 오류 없음)
        assert [event for event, _ in timeline] == ["ready", "ready", "updated", "conflict"]
        winner_id, loser_id = timeline[2][1], timeline[3][1]
        assert {winner_id, loser_id} == {a_user.id, b_user.id}

        responses = {a_user.id: a_response, b_user.id: b_response}
        accepted_invite_of = {a_user.id: b_invite, b_user.id: a_invite}  # 각자 수락한 초대
        assert responses[winner_id].status_code == status.HTTP_200_OK
        assert responses[loser_id].status_code == status.HTTP_409_CONFLICT
        assert responses[loser_id].json() == {"detail": ALREADY_PAIRED}

        after = {row["id"]: row for row in await Pair.all().values()}
        assert set(after) == set(before)  # 원래 초대 두 행 그대로, 새 행 없음
        won_id = accepted_invite_of[winner_id]["pair_id"]
        lost_id = accepted_invite_of[loser_id]["pair_id"]
        assert after[lost_id] == before[lost_id]  # 실패한 초대는 PENDING·partner/pair_key/accepted_at/updated_at 그대로
        small, large = sorted((a_user.id, b_user.id))
        assert after[won_id]["status"] == PairStatus.ACCEPTED
        assert after[won_id]["partner_id"] == winner_id
        assert after[won_id]["pair_key"] == f"{small}:{large}"
        assert await Pair.filter(status=PairStatus.ACCEPTED).count() == 1

        assert [item["pair_id"] for item in a_list["items"]] == [won_id]
        assert [item["pair_id"] for item in b_list["items"]] == [won_id]

    async def race_end_and_accept(self, is_end_first: bool) -> dict[str, Any]:
        """A의 PENDING 초대에 A의 취소(8-6, 화면에서 본 상태 PENDING)와 B의 수락(8-4)을 동시에.

        is_end_first로 행 잠금을 먼저 얻는 쪽을 정함. 뒤 요청은 앞 요청이 잠근 뒤에야 잠금을 시도하고, 앞 요청은
        뒤 요청이 잠금 시도 직전까지 온 걸 본 뒤 잠깐 버팀 → 뒤 요청은 DB 행 잠금에서 막혔다가 앞 요청 커밋 뒤의 상태를 읽음.
        now_kst는 잠금 뒤 처리할 때만 불림: 먼저 처리한 쪽이 first_at, 뒤 쪽이 처리하면 second_at
        (수락이 먼저면 취소는 상태가 달라 409라 now_kst를 부르지 않음, #306).
        결과 비교는 잠금 순서마다 달라서 각 테스트에서 함.
        """
        timeline: list[tuple[str, str, Any]] = []
        first_locked = asyncio.Event()
        second_entered = asyncio.Event()
        first_kind = "end" if is_end_first else "accept"
        lock_invite, lock_pair = PairRepository.lock_invite, PairRepository.lock_pair
        accept_invite, end_pair = PairRepository.accept_invite, PairRepository.end_pair

        async def lock_in_order(kind: str, lock: Any, *args: Any) -> dict[str, Any] | None:
            if kind != first_kind:
                await asyncio.wait_for(first_locked.wait(), ENTER_WAIT_SECONDS)
                timeline.append(("enter", kind, None))
                second_entered.set()
            row = await lock(*args)
            timeline.append(("locked", kind, None if row is None else row["status"]))
            if kind == first_kind:
                first_locked.set()
                await asyncio.wait_for(second_entered.wait(), ENTER_WAIT_SECONDS)
                await asyncio.sleep(HOLD_SECONDS)  # 뒤 요청의 SELECT ... FOR UPDATE가 DB에서 막히게
            return row

        async def lock_invite_in_order(*args: Any) -> dict[str, Any] | None:
            return await lock_in_order("accept", lock_invite, *args)

        async def lock_pair_in_order(*args: Any) -> dict[str, Any] | None:
            return await lock_in_order("end", lock_pair, *args)

        async def accept_and_record(*args: Any) -> None:
            await accept_invite(*args)
            timeline.append(("updated", "accept", None))

        async def end_and_record(*args: Any) -> None:
            await end_pair(*args)
            timeline.append(("updated", "end", None))

        first_at = datetime.now(KST).replace(microsecond=0) + timedelta(minutes=1)
        second_at = first_at + timedelta(minutes=1)
        async with new_client() as a_client, new_client() as b_client:
            a_user = await self.login(a_client, f"pair-end-race-{first_kind}-a@example.com")
            b_user = await self.login(b_client, f"pair-end-race-{first_kind}-b@example.com")
            created = (await a_client.post(INVITES_URL)).json()
            before = (await Pair.all().values())[0]
            accept_url = f"{INVITES_URL}/{created['invite_code']}/accept"

            with (
                patch.object(PairRepository, "lock_invite", lock_invite_in_order),
                patch.object(PairRepository, "lock_pair", lock_pair_in_order),
                patch.object(PairRepository, "accept_invite", accept_and_record),
                patch.object(PairRepository, "end_pair", end_and_record),
                patch("app.services.pairs.now_kst", side_effect=[first_at, second_at]),
            ):
                end_response, accept_response = await asyncio.gather(
                    a_client.post(f"{PAIRS_URL}/{created['pair_id']}/end", json={"expected_status": "PENDING"}),
                    b_client.post(accept_url),
                )

            rows = await Pair.all().values()
            reaccept = await b_client.post(accept_url)  # 끊긴 초대 코드로 다시 수락
            after_reaccept = await Pair.all().values()
            lists = [(await client.get(PAIRS_URL)).json() for client in (a_client, b_client)]

        # 어느 쪽이 먼저든: 행 추가·삭제 없음, 이력 칸 그대로, 다시 수락은 409 "이미 사용된 초대예요."이고 DB 그대로
        assert len(rows) == 1
        saved = rows[0]
        for field in ("id", "requester_id", "invite_code", "created_at"):
            assert saved[field] == before[field], field
        assert saved["requester_id"] == a_user.id
        assert reaccept.status_code == status.HTTP_409_CONFLICT
        assert reaccept.json() == {"detail": INVITE_USED}
        assert after_reaccept == rows
        return {
            "timeline": timeline,
            "saved": saved,
            "end_response": end_response,
            "accept_response": accept_response,
            "lists": lists,
            "pair_id": created["pair_id"],
            "a_user_id": a_user.id,
            "b_user_id": b_user.id,
            "first_at": first_at,
            "second_at": second_at,
        }

    async def test_end_locks_first_then_accept_is_409(self) -> None:
        """끊기가 먼저 잠금 → 끊기 200·수락 409 "이미 사용된 초대예요.", partner·accepted_at은 null 그대로."""
        result = await self.race_end_and_accept(is_end_first=True)

        assert result["end_response"].status_code == status.HTTP_200_OK
        assert result["end_response"].json() == {"pair_id": result["pair_id"], "status": "ENDED"}
        assert result["lists"] == [{"items": []}, {"items": []}]

        assert result["timeline"] == [
            ("locked", "end", PairStatus.PENDING),
            ("enter", "accept", None),
            ("updated", "end", None),
            ("locked", "accept", PairStatus.ENDED),  # 끊기 커밋 뒤에야 잠금 → ENDED를 보고 409
        ]
        assert result["accept_response"].status_code == status.HTTP_409_CONFLICT
        assert result["accept_response"].json() == {"detail": INVITE_USED}
        saved = result["saved"]
        assert saved["status"] == PairStatus.ENDED
        assert saved["pair_key"] is None
        assert saved["partner_id"] is None
        assert saved["accepted_at"] is None
        assert as_kst(saved["updated_at"]) == result["first_at"]  # 끊은 시각

    async def test_accept_locks_first_then_stale_cancel_is_409(self) -> None:
        """수락이 먼저 잠금 → 수락 200·취소 409 (#306). 취소는 잠금 뒤 ACCEPTED를 보고 바꾸지 않음.

        관계는 수락한 그대로: ACCEPTED, partner·pair_key·accepted_at·updated_at 모두 수락 값, 두 사람 목록에 보임.
        """
        result = await self.race_end_and_accept(is_end_first=False)

        assert result["timeline"] == [
            ("locked", "accept", PairStatus.PENDING),
            ("enter", "end", None),
            ("updated", "accept", None),
            ("locked", "end", PairStatus.ACCEPTED),  # 수락 커밋 뒤에야 잠금 → ACCEPTED를 보고 409, 끊지 않음
        ]
        accept_response = result["accept_response"]
        assert accept_response.status_code == status.HTTP_200_OK
        assert accept_response.json()["accepted_at"] == result["first_at"].isoformat()
        assert result["end_response"].status_code == status.HTTP_409_CONFLICT
        assert result["end_response"].json() == {
            "detail": "그사이 짝꿍 상태가 바뀌었어요. 목록을 다시 불러와 주세요.",
            "code": "PAIR_STATUS_CHANGED",
        }
        saved = result["saved"]
        small, large = sorted((result["a_user_id"], result["b_user_id"]))
        assert saved["status"] == PairStatus.ACCEPTED
        assert saved["partner_id"] == result["b_user_id"]
        assert saved["pair_key"] == f"{small}:{large}"
        assert as_kst(saved["accepted_at"]) == result["first_at"]
        assert as_kst(saved["updated_at"]) == result["first_at"]  # 수락한 시각 그대로 (취소가 안 바꿈)
        assert [[item["pair_id"] for item in listed["items"]] for listed in result["lists"]] == [
            [result["pair_id"]],
            [result["pair_id"]],
        ]
