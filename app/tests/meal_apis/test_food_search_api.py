"""10-8 음식 목록·검색 API `GET /api/v1/foods?q=` (api.md 10-8)."""

from decimal import Decimal
from typing import Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from starlette import status
from tortoise import connections
from tortoise.contrib.test import TestCase

from app.main import app
from app.models.foods import Food
from app.tests.factories import DEFAULT_PASSWORD, make_signup_data

URL = "/api/v1/foods"
FIELDS = {
    "id",
    "name",
    "model_label",
    "serving_size",
    "serving_unit",
    "kcal",
    "carbs_g",
    "sugar_g",
    "sodium_mg",
    "protein_g",
    "fat_g",
}


def new_client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def login(client: AsyncClient, email: str) -> None:
    await client.post("/api/v1/auth/signup", json=make_signup_data(email))
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


async def make_food(name: str, model_label: str | None, **values: Any) -> Food:
    defaults: dict[str, Any] = {
        "serving_size": Decimal("800"),
        "serving_unit": "ML",
        "kcal": Decimal("488.0"),
        "carbs_g": Decimal("84.6"),
        "sugar_g": Decimal("6.6"),
        "sodium_mg": Decimal("2176.0"),
        "protein_g": Decimal("19.2"),
        "fat_g": Decimal("6.7"),
    }
    return await Food.create(
        name=name, model_label=model_label, mfds_code=f"FAKE-{model_label or name}", **(defaults | values)
    )


async def search(client: AsyncClient, q: str | None = None) -> list[dict[str, Any]]:
    response = await client.get(URL, params=None if q is None else {"q": q})
    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert set(body) == {"items"}
    return body["items"]


class TestFoodSearchAPI(TestCase):
    async def test_without_q_returns_all_in_id_order_with_spec_fields(self) -> None:
        """q가 없으면 전부 id 순. 명세 11개 필드만 (mfds_code·created_at 없음), 숫자는 JSON 숫자."""
        noodle = await make_food("잔치국수", "잔치국수")
        soup = await make_food("닭개장_가짜", "닭개장", serving_unit="G", carbs_g=None, fat_g=None)
        async with new_client() as client:
            await login(client, "food-all@example.com")
            items = await search(client)

        assert [item["id"] for item in items] == [noodle.id, soup.id]
        assert items[0] == {
            "id": noodle.id,
            "name": "잔치국수",
            "model_label": "잔치국수",
            "serving_size": 800.0,
            "serving_unit": "ML",
            "kcal": 488.0,
            "carbs_g": 84.6,
            "sugar_g": 6.6,
            "sodium_mg": 2176.0,
            "protein_g": 19.2,
            "fat_g": 6.7,
        }
        assert set(items[1]) == FIELDS
        assert (items[1]["serving_unit"], items[1]["carbs_g"], items[1]["fat_g"]) == ("G", None, None)

    async def test_null_serving_values_stay_null(self) -> None:
        """DB 값 그대로 : serving_size·serving_unit이 null이면 null (시드는 항상 채우지만 컬럼은 null 허용)."""
        empty = {key: None for key in FIELDS - {"id", "name", "model_label"}}
        food = await make_food("빈칸", "빈칸", **empty)
        async with new_client() as client:
            await login(client, "food-null@example.com")
            items = await search(client)

        assert items == [{**{key: None for key in FIELDS}, "id": food.id, "name": "빈칸", "model_label": "빈칸"}]

    async def test_q_matches_name_or_model_label(self) -> None:
        """name·model_label 중 하나라도 부분 일치. 앞뒤 공백은 지우고 찾음."""
        by_name = await make_food("멸치국수_가짜", "잔치국수")
        by_label = await make_food("면요리_가짜", "비빔국수")
        await make_food("김치찌개_가짜", "김치찌개")
        async with new_client() as client:
            await login(client, "food-q@example.com")
            noodle = await search(client, " 국수 ")
            name_only = await search(client, "멸치")
            label_only = await search(client, "비빔")

        assert [item["id"] for item in noodle] == [by_name.id, by_label.id]
        assert [item["id"] for item in name_only] == [by_name.id]
        assert [item["id"] for item in label_only] == [by_label.id]

    async def test_search_only_food_is_listed_with_null_label(self) -> None:
        """분류 모델에 없는 검색용 음식(model_label null)도 이름으로 찾고, 전체 목록에도 나옴."""
        labeled = await make_food("잔치국수", "잔치국수")
        search_only = await make_food("가짜콤비네이션피자", None)
        async with new_client() as client:
            await login(client, "food-search-only@example.com")
            found = await search(client, "피자")
            everything = await search(client)

        assert [(item["id"], item["name"], item["model_label"]) for item in found] == [
            (search_only.id, "가짜콤비네이션피자", None)
        ]
        assert [item["id"] for item in everything] == [labeled.id, search_only.id]

    async def test_blank_q_returns_all_and_no_match_is_empty(self) -> None:
        await make_food("잔치국수", "잔치국수")
        await make_food("김치찌개", "김치찌개")
        async with new_client() as client:
            await login(client, "food-blank@example.com")
            blank = await search(client, "   ")
            empty = await search(client, "")
            missing = await search(client, "피자")

        assert (len(blank), len(empty), missing) == (2, 2, [])

    async def test_percent_and_underscore_are_plain_characters(self) -> None:
        """LIKE 와일드카드로 쓰이지 않음 : %·_는 그 글자가 들어간 음식만."""
        underscored = await make_food("닭개장_가짜", "닭개장")
        await make_food("잔치국수", "잔치국수")
        async with new_client() as client:
            await login(client, "food-like@example.com")
            percent = await search(client, "%")
            underscore = await search(client, "_")

        assert percent == []
        assert [item["id"] for item in underscore] == [underscored.id]

    async def test_requires_login(self) -> None:
        async with new_client() as client:
            response = await client.get(URL)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_food_lookup_is_one_query_regardless_of_rows(self) -> None:
        """음식 조회는 행 수와 상관없이 1번. 인증(사용자 조회) 쿼리와 나눠서 셈."""
        async with new_client() as client:
            await login(client, "food-n1@example.com")
            counts = []
            for rows in (1, 5):
                for index in range(rows - len(await Food.all())):
                    await make_food(f"음식{rows}-{index}", f"라벨{rows}-{index}")
                connection = connections.get("models")
                with patch.object(
                    type(connection), "execute_query", autospec=True, side_effect=type(connection).execute_query
                ) as spy:
                    items = await search(client)
                assert len(items) == rows
                sqls = [str(call.args[1]) for call in spy.call_args_list]
                food_sqls = [sql for sql in sqls if "`foods`" in sql]
                user_sqls = [sql for sql in sqls if "`users`" in sql]
                assert len(food_sqls) + len(user_sqls) == len(sqls)  # 다른 쿼리 없음
                counts.append((len(food_sqls), len(user_sqls)))

        assert counts[0][1] > 0  # 인증 쿼리를 실제로 세고 있는지
        assert counts == [(1, counts[0][1]), (1, counts[0][1])]
