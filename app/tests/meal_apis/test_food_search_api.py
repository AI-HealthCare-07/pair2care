"""10-8 음식 목록·검색 API `GET /api/v1/foods?q=` (api.md 10-8)."""

import unicodedata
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

    async def test_q_ignores_spaces_on_both_sides(self) -> None:
        """띄어쓰기가 달라도 찾음 : 검색어에 공백이 있어도, 이름에 공백이 있어도. 전각·NBSP 공백, 여러 칸도."""
        spaced = await make_food("크림 스파게티", None)
        joined = await make_food("토마토스파게티", None)
        async with new_client() as client:
            await login(client, "food-space@example.com")
            no_space = await search(client, "크림스파게티")
            with_space = await search(client, "토마토 스파게티")
            many_spaces = await search(client, "크림  스 파게티")
            odd_spaces = await search(client, "크림\u3000스\u00a0파게티")

        assert [item["id"] for item in no_space] == [spaced.id]
        assert [item["id"] for item in with_space] == [joined.id]
        assert [item["id"] for item in many_spaces] == [spaced.id]
        assert [item["id"] for item in odd_spaces] == [spaced.id]

    async def test_q_matches_alternate_spellings(self) -> None:
        """식단 챗봇과 같은 표기 규칙 : 계란→달걀, 까스→가스, 자장→짜장. 이름 일부여도 찾고, model_label도 봄."""
        rolled = await make_food("달걀말이", None)
        pork = await make_food("돈가스", None)
        cheese = await make_food("치즈돈가스", None)
        noodle = await make_food("짜장면", None)
        labeled = await make_food("등심돈가스_가짜", "등심가스")
        async with new_client() as client:
            await login(client, "food-spelling@example.com")
            egg = await search(client, "계란")
            katsu = await search(client, "돈까스")
            jajang = await search(client, "자장면")
            label = await search(client, "등심 까스")

        assert [item["id"] for item in egg] == [rolled.id]
        assert [item["id"] for item in katsu] == [pork.id, cheese.id, labeled.id]
        assert [item["id"] for item in jajang] == [noodle.id]
        assert [item["id"] for item in label] == [labeled.id]

    async def test_shortening_spelling_matches_whole_name_only(self) -> None:
        """글자를 지우기만 하는 규칙(물냉면 → 냉면)은 이름 전체가 같을 때만 : 물냉면이 비빔냉면까지 넓어지지 않음."""
        cold = await make_food("냉면_가짜", "냉면")
        await make_food("비빔냉면", None)
        async with new_client() as client:
            await login(client, "food-naengmyeon@example.com")
            water = await search(client, "물냉면")
            plain = await search(client, "냉면")

        assert [item["id"] for item in water] == [cold.id]
        assert len(plain) == 2  # "냉면" 그대로는 기존처럼 부분 일치

    async def test_q_ignores_case_and_unicode_composition(self) -> None:
        """대소문자를 무시하고(그 전 DB 비교와 같음), 자모가 풀린(NFD) 검색어도 NFC 이름을 찾음."""
        chicken = await make_food("BBQ치킨", None)
        async with new_client() as client:
            await login(client, "food-case@example.com")
            lower = await search(client, "bbq")
            decomposed = await search(client, unicodedata.normalize("NFD", "치킨"))

        assert [item["id"] for item in lower] == [chicken.id]
        assert [item["id"] for item in decomposed] == [chicken.id]

    async def test_q_composes_jamo_split_by_spaces(self) -> None:
        """공백을 먼저 지우고 NFC로 맞춤: 풀린 자모 사이에 공백이 끼어도(ㅊ ㅣ킨) 이름을 찾음."""
        chicken = await make_food("BBQ치킨", None)
        split_jamo = "\u110e \u1175\ud0a8"  # 초성 ㅊ, 공백, 중성 ㅣ, 킨
        async with new_client() as client:
            await login(client, "food-split-jamo@example.com")
            found = await search(client, split_jamo)

        assert [item["id"] for item in found] == [chicken.id]

    async def test_food_matching_both_names_is_listed_once_in_id_order(self) -> None:
        """name·model_label이 둘 다 맞아도 한 번, id 순 (27종 라벨이 검색용 음식에 붙은 모양). 한 글자 검색도 그대로."""
        pizza = await make_food("콤비네이션피자", "피자")
        rice = await make_food("쌀밥", None)
        bibim = await make_food("비빔밥", None)
        async with new_client() as client:
            await login(client, "food-once@example.com")
            pizzas = await search(client, "피 자")
            rices = await search(client, "밥")

        assert [item["id"] for item in pizzas] == [pizza.id]
        assert [item["id"] for item in rices] == [rice.id, bibim.id]

    async def test_requires_login(self) -> None:
        async with new_client() as client:
            response = await client.get(URL)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    async def test_food_lookup_is_one_query_regardless_of_rows(self) -> None:
        """음식 조회는 행 수와 상관없이 1번 (검색어가 없을 때도, 띄어쓰기가 다른 검색어일 때도). 인증(사용자 조회) 쿼리와 나눠서 셈."""
        async with new_client() as client:
            await login(client, "food-n1@example.com")
            counts = []
            for rows in (1, 5):
                for index in range(rows - len(await Food.all())):
                    await make_food(f"음식{rows}-{index}", f"라벨{rows}-{index}")
                connection = connections.get("models")
                for q in (None, "음 식"):
                    with patch.object(
                        type(connection), "execute_query", autospec=True, side_effect=type(connection).execute_query
                    ) as spy:
                        items = await search(client, q)
                    assert len(items) == rows
                    sqls = [str(call.args[1]) for call in spy.call_args_list]
                    food_sqls = [sql for sql in sqls if "`foods`" in sql]
                    user_sqls = [sql for sql in sqls if "`users`" in sql]
                    assert len(food_sqls) + len(user_sqls) == len(sqls)  # 다른 쿼리 없음
                    counts.append((len(food_sqls), len(user_sqls)))

        assert counts[0][1] > 0  # 인증 쿼리를 실제로 세고 있는지
        assert counts == [(1, counts[0][1])] * 4
