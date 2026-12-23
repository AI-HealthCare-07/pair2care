import json
from datetime import datetime
from http.client import IncompleteRead
from io import BytesIO
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.apis.v1 import garden_routers
from app.dependencies.security import get_request_user
from app.dtos.garden_weather import GardenScene
from app.models.users import Region
from app.services import garden_weather
from app.services.garden_weather import SEOUL_TIME, forecast_issue, scene_from_forecast

NOW = datetime(2026, 12, 23, 14, 5, tzinfo=SEOUL_TIME)


def forecast_row(category: str, value: str, time: str = "1400") -> dict[str, str]:
    return {"category": category, "fcstValue": value, "fcstDate": "20261223", "fcstTime": time}


@pytest.mark.parametrize(
    ("precipitation", "sky", "scene"),
    [("0", "1", "clear"), ("0", "4", "cloudy"), ("1", "1", "rain"), ("2", "4", "rain"), ("3", "4", "snow")],
)
def test_scene_uses_precipitation_and_sky_from_same_hour(precipitation: str, sky: str, scene: str) -> None:
    rows = [
        forecast_row("PTY", "3", "1600"),
        forecast_row("SKY", sky),
        forecast_row("PTY", precipitation),
    ]
    payload = {"response": {"header": {"resultCode": "00"}, "body": {"items": {"item": rows}}}}
    assert scene_from_forecast(payload, NOW) == scene


def test_missing_precipitation_does_not_look_clear() -> None:
    payload = {
        "response": {
            "header": {"resultCode": "00"},
            "body": {"items": {"item": [forecast_row("SKY", "1"), forecast_row("PTY", "0", "1600")]}},
        },
    }
    assert scene_from_forecast(payload, NOW) is None
    assert scene_from_forecast({"response": {"header": {"resultCode": "03"}}}, NOW) is None


def test_forecast_issue_before_publication_and_across_midnight() -> None:
    assert forecast_issue(NOW).strftime("%Y%m%d %H%M") == "20261223 1100"
    assert forecast_issue(NOW.replace(minute=10)).strftime("%H%M") == "1400"
    assert forecast_issue(NOW.replace(hour=0)).strftime("%Y%m%d %H%M") == "20261222 2300"


def test_api_validates_region_and_returns_scene(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FastAPI()
    app.include_router(garden_routers.garden_router)
    app.dependency_overrides[get_request_user] = lambda: object()
    read_scene = AsyncMock(return_value=GardenScene.SNOW)
    monkeypatch.setattr(garden_weather, "read_garden_scene", read_scene)

    with TestClient(app) as client:
        assert client.get("/garden/weather", params={"region": "강원"}).json() == {"scene": "snow"}
        assert client.get("/garden/weather", params={"region": "139.0,36.0"}).status_code == 422
    assert read_scene.await_count == 1
    assert read_scene.call_args.args[0] is Region.GANGWON


def test_provider_request_uses_regional_grid_and_published_issue(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [forecast_row("PTY", "3")]
    response = {"response": {"header": {"resultCode": "00"}, "body": {"items": {"item": rows}}}}

    def fake_open(url: str, timeout: int) -> BytesIO:
        address = urlsplit(url)
        assert address.hostname == "apis.data.go.kr"
        assert address.path.endswith("/getVilageFcst")
        query = parse_qs(address.query)
        assert query["base_date"] == ["20261223"]
        assert query["base_time"] == ["1100"]
        assert (query["nx"], query["ny"]) == (["60"], ["127"])
        assert timeout == 3
        return BytesIO(json.dumps(response).encode())

    monkeypatch.setattr(garden_weather, "urlopen", fake_open)
    assert garden_weather._fetch_forecast(Region.SEOUL, "fixture-only", NOW) is GardenScene.SNOW


def test_truncated_response_falls_back_to_default_scene(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_open(url: str, timeout: int) -> BytesIO:
        raise IncompleteRead(b"{")

    monkeypatch.setattr(garden_weather, "urlopen", broken_open)
    assert garden_weather._fetch_forecast(Region.SEOUL, "fixture-only", NOW) is None
