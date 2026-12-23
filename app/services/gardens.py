"""내 정원 저장, 짝꿍 정원 보기, 비밀 열매 (api.md 8-14, 8-15)."""

from typing import Final

from fastapi import HTTPException, status
from tortoise.transactions import in_transaction

from app.dtos.gardens import (
    FruitResponse,
    FruitSaveRequest,
    GardenSaveRequest,
    PartnerGarden,
    PartnerGardensResponse,
)
from app.models.gardens import FruitMode, Garden, GardenFruit
from app.models.users import User
from app.repositories.garden_repository import GardenRepository
from app.repositories.pair_repository import PairRepository
from app.services.active_user import lock_active_user

FULL_STAGE: Final = 4  # 나무가 다 자란 단계 (열매)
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

    # shortcut: 물방울이 데모까지 브라우저에 있어서 화면이 보낸 단계를 그대로 믿음. 물방울을 서버로 옮기면 서버가 계산
    async def save(self, user: User, data: GardenSaveRequest) -> None:
        async with in_transaction() as conn:
            await lock_active_user(user.id, conn)  # 계정 삭제가 끝난 뒤 정원이 다시 남지 않게
            await self._gardens.save(user.id, data.stage, data.pet, is_full=data.stage == FULL_STAGE, using_db=conn)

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
