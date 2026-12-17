from app.dtos.auth import ConsentItem
from app.models.user_consents import UserConsent


class UserConsentRepository:
    def __init__(self):
        self._model = UserConsent

    async def create_many(self, user_id: int, consents: list[ConsentItem]) -> None:
        await self._model.bulk_create(
            [
                self._model(user_id=user_id, agreement=c.agreement, version=c.version, is_agreed=c.is_agreed)
                for c in consents
            ]
        )

    async def latest_by_agreement(self, user_id: int) -> dict[str, UserConsent]:
        """종류별 최신 행 (현재 동의 상태, api.md 2-6). 행이 쌓이는 구조라 id가 클수록 나중."""
        rows = await self._model.filter(user_id=user_id).order_by("id")
        return {row.agreement: row for row in rows}  # 같은 종류는 뒤 행이 덮어씀

    async def create(self, user_id: int, consent: ConsentItem) -> UserConsent:
        return await self._model.create(
            user_id=user_id, agreement=consent.agreement, version=consent.version, is_agreed=consent.is_agreed
        )

    async def agreed_user_ids(self, agreement: str) -> set[int]:
        """지금 이 동의를 켜 둔 사용자 id (사람마다 최신 행이 동의, 2-6과 같은 id 순서). 철회하면 빠짐.

        shortcut: 동의 행 전부를 한 번에 읽음, 사용자가 수만 명이 되면 최신 행만 고르는 SQL로 바꿀 것
        """
        rows = await self._model.filter(agreement=agreement).order_by("id").values_list("user_id", "is_agreed")
        latest = dict(rows)  # 같은 사람은 뒤(나중) 행이 덮어씀
        return {user_id for user_id, is_agreed in latest.items() if is_agreed}
