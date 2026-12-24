"""내 정원, 물 주기와 펫, 짝꿍 정원 보기, 비밀 열매 (api.md 8-14, 8-15)."""

from bisect import bisect_right
from typing import Final
from uuid import UUID

from fastapi import HTTPException, status
from tortoise import BaseDBAsyncClient
from tortoise.transactions import in_transaction

from app.core.exceptions import AppError, ErrorCode
from app.core.logger import default_logger as logger
from app.dtos.gardens import (
    FruitResponse,
    FruitSaveRequest,
    MyGardenResponse,
    PartnerGarden,
    PartnerGardensResponse,
)
from app.models.drop_transactions import DropSource
from app.models.gardens import FruitMode, Garden, GardenFruit
from app.models.users import User
from app.repositories.drop_transaction_repository import DropTransactionRepository
from app.repositories.garden_repository import GardenRepository
from app.repositories.pair_repository import PairRepository
from app.services.active_user import lock_active_user
from app.services.crisis_notice import crisis_notice_for
from app.services.drop_spending import DropSpending, run_locked

STAGE_WATERS: Final = (0, 4, 8, 14, 20)  # 단계마다 필요한 물 준 횟수 (화면 gardenStages와 같게). 마지막이 다 자란 나무
WATER_COST: Final = 1
PET_COSTS: Final = (25, 40, 40, 15, 15, 5, 60, 60, 60, 60)  # 펫 번호 순서 (화면 gardenPets와 같게, 새 펫은 맨 뒤에만)
FULL_TREE_DETAIL: Final = "나무가 이미 다 자랐어요."
PET_OWNED_DETAIL: Final = "이미 산 펫이에요."
PET_NOT_OWNED_DETAIL: Final = "아직 사지 않은 펫이에요."
CRISIS_PET_NAME_DETAIL: Final = "이 이름은 저장하지 않았어요."
NOT_PARTNER_DETAIL: Final = "짝꿍을 찾을 수 없어요."
MODE_LOCKED_DETAIL: Final = "이미 열린 열매가 있어서 방식을 바꿀 수 없어요."
CHOICE_LOCKED_DETAIL: Final = "이미 열린 열매는 바꿀 수 없어요."


def choice_field(is_requester: bool, mode: FruitMode) -> str:
    return f"{'requester' if is_requester else 'partner'}_{mode.lower()}"


class FruitView:
    """한 사람이 보는 비밀 열매.

    선물은 나무를 키운 사람이 받고, 벌칙은 나무를 키운 사람의 짝꿍이 함.
    그래서 선물은 받을 사람의 나무, 벌칙은 숨긴 사람의 나무가 다 자라면 열림.
    """

    def __init__(self, fruit: GardenFruit, is_requester: bool, mine: Garden | None, partner: Garden | None) -> None:
        self.fruit = fruit
        self.my_field = choice_field(is_requester, fruit.mode)
        self.my_choice: int | None = getattr(fruit, self.my_field)
        self.partner_choice: int | None = getattr(fruit, choice_field(not is_requester, fruit.mode))
        is_my_tree_full = mine is not None and mine.has_grown
        is_partner_tree_full = partner is not None and partner.has_grown
        is_gift = fruit.mode == FruitMode.GIFT
        self.is_mine_open = is_partner_tree_full if is_gift else is_my_tree_full
        self.is_partner_open = is_my_tree_full if is_gift else is_partner_tree_full

    @property
    def is_mode_locked(self) -> bool:
        """열렸어도 아직 안 골랐으면 보인 내용이 없으니 바꿀 수 있음."""
        return (self.is_mine_open and self.my_choice is not None) or (
            self.is_partner_open and self.partner_choice is not None
        )

    def response(self) -> FruitResponse:
        return FruitResponse(
            mode=self.fruit.mode,
            is_mode_locked=self.is_mode_locked,
            my_choice=self.my_choice,
            is_my_fruit_open=self.is_mine_open,
            partner_choice=self.partner_choice if self.is_partner_open else None,
            is_partner_fruit_open=self.is_partner_open,
        )


class GardenService:
    def __init__(self) -> None:
        self._gardens = GardenRepository()
        self._pairs = PairRepository()
        self._drops = DropTransactionRepository()

    async def read(self, user: User) -> MyGardenResponse:
        async with in_transaction() as conn:  # 잔액과 정원을 같은 시점으로 읽음 (잠금 없음)
            return await self._response(await self._gardens.get_or_new(user.id, conn), conn)

    async def water(self, user: User, request_id: UUID) -> MyGardenResponse:
        async def work(conn: BaseDBAsyncClient) -> MyGardenResponse:
            spending = DropSpending(user.id, DropSource.GARDEN, "water", WATER_COST, request_id, conn)
            is_done = await spending.is_done()
            garden = await self._gardens.get_or_new(user.id, conn)
            if not is_done:
                if garden.water >= STAGE_WATERS[-1]:
                    raise HTTPException(status.HTTP_409_CONFLICT, FULL_TREE_DETAIL)
                await spending.pay()
                garden.water += 1
                garden.stage = bisect_right(STAGE_WATERS, garden.water) - 1
                garden.has_grown = garden.has_grown or garden.water >= STAGE_WATERS[-1]
                await self._gardens.save(garden, conn)
            return await self._response(garden, conn)

        return await run_locked(user.id, work)

    async def buy_pet(self, user: User, pet: int, request_id: UUID) -> MyGardenResponse:
        async def work(conn: BaseDBAsyncClient) -> MyGardenResponse:
            spending = DropSpending(user.id, DropSource.GARDEN, f"pet{pet}", PET_COSTS[pet], request_id, conn)
            is_done = await spending.is_done()
            garden = await self._gardens.get_or_new(user.id, conn)
            pets = garden.pets or []
            if not is_done:
                if pet in pets:
                    raise HTTPException(status.HTTP_409_CONFLICT, PET_OWNED_DETAIL)
                await spending.pay()
                garden.pets = [*pets, pet]
                await self._gardens.save(garden, conn)
            return await self._response(garden, conn)

        return await run_locked(user.id, work)

    async def place_pet(self, user: User, pet: int | None) -> MyGardenResponse:
        async def work(conn: BaseDBAsyncClient) -> MyGardenResponse:
            garden = await self._gardens.get_or_new(user.id, conn)
            if pet is not None and pet not in (garden.pets or []):
                raise HTTPException(status.HTTP_409_CONFLICT, PET_NOT_OWNED_DETAIL)
            if garden.pet != pet:
                garden.pet = pet  # type: ignore[assignment]
                await self._gardens.save(garden, conn)
            return await self._response(garden, conn)

        return await run_locked(user.id, work)

    async def name_pet(self, user: User, pet: int, name: str) -> MyGardenResponse:
        # 짝꿍에게 보이는 글이라 위기 표현이면 저장하지 않고 상담 안내만 (응원 8-12와 같음, #655 성은 리뷰)
        notice = crisis_notice_for(name)
        if notice is not None:
            logger.info("위기 표현 안내 1건 (펫 이름)")  # 내용은 남기지 않음
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=CRISIS_PET_NAME_DETAIL,
                code=ErrorCode.CRISIS_PET_NAME,
                extra={"crisis_notice": notice},
            )

        async def work(conn: BaseDBAsyncClient) -> MyGardenResponse:
            garden = await self._gardens.get_or_new(user.id, conn)
            if pet not in (garden.pets or []):
                raise HTTPException(status.HTTP_409_CONFLICT, PET_NOT_OWNED_DETAIL)
            names = {key: value for key, value in (garden.pet_names or {}).items() if key != str(pet)}
            garden.pet_names = names | ({str(pet): name} if name else {})
            await self._gardens.save(garden, conn)
            return await self._response(garden, conn)

        return await run_locked(user.id, work)

    async def _response(self, garden: Garden, conn: BaseDBAsyncClient) -> MyGardenResponse:
        return MyGardenResponse(
            balance=await self._drops.balance_of(garden.user_id, conn),
            water=garden.water,
            stage=garden.stage,
            pets=garden.pets or [],
            pet=garden.pet,
            pet_names=garden.pet_names or {},
        )

    async def list_partners(self, user: User) -> PartnerGardensResponse:
        """지금 맺어진(ACCEPTED) 짝꿍만, 최근에 맺은 짝꿍 먼저."""
        pairs = await self._pairs.list_accepted(user.id)
        partner_ids = [
            pair["partner_id"] if pair["requester_id"] == user.id else pair["requester_id"] for pair in pairs
        ]
        gardens = await self._gardens.list_by_users([user.id, *partner_ids])
        fruits = await self._gardens.list_fruits([pair["id"] for pair in pairs])
        items = []
        for pair, partner_id in zip(pairs, partner_ids, strict=True):
            is_requester = pair["requester_id"] == user.id
            garden = gardens.get(partner_id)
            fruit = fruits.get(pair["id"]) or GardenFruit(pair_id=pair["id"])
            items.append(
                PartnerGarden(
                    user_id=partner_id,
                    nickname=pair["partner_nickname"] if is_requester else pair["requester_nickname"],
                    stage=garden.stage if garden else None,
                    pet=garden.pet if garden else None,
                    pet_name=(garden.pet_names or {}).get(str(garden.pet)) if garden else None,
                    fruit=FruitView(fruit, is_requester, gardens.get(user.id), garden).response(),
                )
            )
        return PartnerGardensResponse(items=items)

    async def save_fruit(self, user: User, partner_id: int, data: FruitSaveRequest) -> FruitResponse:
        async with in_transaction() as conn:
            await lock_active_user(user.id, conn)  # 잠금 순서는 계정 삭제와 같이 users → pairs
            pair = await self._pairs.lock_accepted(user.id, partner_id, conn)
            if pair is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_PARTNER_DETAIL)
            is_requester = pair.requester_id == user.id  # type: ignore[attr-defined]
            gardens = await self._gardens.lock_by_users([user.id, partner_id], using_db=conn)
            trees = (gardens.get(user.id), gardens.get(partner_id))
            fruit = await self._gardens.get_or_create_fruit(pair.id, using_db=conn)
            if data.mode != fruit.mode:
                if FruitView(fruit, is_requester, *trees).is_mode_locked:
                    raise HTTPException(status.HTTP_409_CONFLICT, MODE_LOCKED_DETAIL)
                fruit.mode = data.mode
            view = FruitView(fruit, is_requester, *trees)
            if data.choice is not None and data.choice != view.my_choice:
                if view.is_mine_open and view.my_choice is not None:
                    raise HTTPException(status.HTTP_409_CONFLICT, CHOICE_LOCKED_DETAIL)
                setattr(fruit, view.my_field, data.choice)
            await fruit.save(using_db=conn)
            return FruitView(fruit, is_requester, *trees).response()
