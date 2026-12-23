"""내 정원 저장과 짝꿍 정원 보기 (api.md 8-14)."""

from tortoise.transactions import in_transaction

from app.dtos.gardens import GardenSaveRequest, PartnerGarden, PartnerGardensResponse
from app.models.users import User
from app.repositories.garden_repository import GardenRepository
from app.repositories.pair_repository import PairRepository
from app.services.active_user import lock_active_user


class GardenService:
    def __init__(self) -> None:
        self._gardens = GardenRepository()

    # shortcut: 물방울이 데모까지 브라우저에 있어서 화면이 보낸 단계를 그대로 믿음. 물방울을 서버로 옮기면 서버가 계산
    async def save(self, user: User, data: GardenSaveRequest) -> None:
        async with in_transaction() as conn:
            await lock_active_user(user.id, conn)  # 계정 삭제가 끝난 뒤 정원이 다시 남지 않게
            await self._gardens.save(user.id, data.stage, data.pet, using_db=conn)

    async def list_partners(self, user: User) -> PartnerGardensResponse:
        """지금 맺어진(ACCEPTED) 짝꿍만, 최근에 맺은 짝꿍 먼저."""
        partners = [
            (pair["partner_id"], pair["partner_nickname"])
            if pair["requester_id"] == user.id
            else (pair["requester_id"], pair["requester_nickname"])
            for pair in await PairRepository().list_accepted(user.id)
        ]
        gardens = await self._gardens.list_by_users([user_id for user_id, _ in partners])
        items = []
        for user_id, nickname in partners:
            garden = gardens.get(user_id)
            items.append(
                PartnerGarden(
                    user_id=user_id,
                    nickname=nickname,
                    stage=garden.stage if garden else None,
                    pet=garden.pet if garden else None,
                )
            )
        return PartnerGardensResponse(items=items)
