import asyncio
import json
from datetime import datetime, timedelta
from http.client import HTTPException
from time import monotonic
from urllib.error import URLError
from urllib.parse import unquote, urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from app.core import config
from app.dtos.garden_weather import GardenScene, GardenWeatherResponse
from app.models.users import Region

KMA_FORECAST_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
SEOUL_TIME = ZoneInfo("Asia/Seoul")
FORECAST_TTL_SECONDS = 3600
UNAVAILABLE_TTL_SECONDS = 60
PRECIPITATION_SCENES = {"1": GardenScene.RAIN, "2": GardenScene.RAIN, "3": GardenScene.SNOW, "4": GardenScene.RAIN}
SKY_SCENES = {"1": GardenScene.CLEAR, "3": GardenScene.CLOUDY, "4": GardenScene.CLOUDY}

# 시도별 대표 지점의 기상청 단기예보 격자임.
REGION_GRID: dict[Region, tuple[int, int]] = {
    Region.SEOUL: (60, 127),
    Region.BUSAN: (98, 76),
    Region.DAEGU: (89, 90),
    Region.INCHEON: (55, 124),
    Region.GWANGJU: (58, 74),
    Region.DAEJEON: (67, 100),
    Region.ULSAN: (102, 84),
    Region.SEJONG: (66, 103),
    Region.GYEONGGI: (60, 121),
    Region.GANGWON: (73, 134),
    Region.CHUNGBUK: (69, 106),
    Region.CHUNGNAM: (55, 106),
    Region.JEONBUK: (63, 89),
    Region.JEONNAM: (50, 67),
    Region.GYEONGBUK: (87, 106),
    Region.GYEONGNAM: (91, 77),
    Region.JEJU: (52, 38),
}
_cache: dict[Region, tuple[float, GardenScene | None]] = {}
_region_locks = {region: asyncio.Lock() for region in Region}


def forecast_issue(now: datetime) -> datetime:
    # 정시 발표 후 제공까지 10분을 기다리고, 그전에는 이전 회차를 사용함.
    ready = now - timedelta(minutes=10)
    return ready.replace(minute=0, second=0, microsecond=0) - timedelta(hours=(ready.hour - 2) % 3)


def scene_from_forecast(payload: object, now: datetime) -> GardenScene | None:
    if not isinstance(payload, dict):
        return None
    try:
        response = payload["response"]
        if response["header"]["resultCode"] != "00":
            return None
        items = response["body"]["items"]["item"]
    except (KeyError, TypeError):
        return None
    if not isinstance(items, list):
        return None

    hour = now.replace(minute=0, second=0, microsecond=0)
    for forecast_at in (hour, hour + timedelta(hours=1)):
        date = forecast_at.strftime("%Y%m%d")
        time = forecast_at.strftime("%H%M")
        values = {
            row.get("category"): str(row.get("fcstValue"))
            for row in items
            if isinstance(row, dict)
            and str(row.get("fcstDate")) == date
            and str(row.get("fcstTime")) == time
            and row.get("category") in ("PTY", "SKY")
        }
        precipitation = values.get("PTY", "")
        scene = (
            SKY_SCENES.get(values.get("SKY", "")) if precipitation == "0" else PRECIPITATION_SCENES.get(precipitation)
        )
        if scene is not None:
            return scene
    return None


def _fetch_forecast(region: Region, service_key: str, now: datetime) -> GardenScene | None:
    issue = forecast_issue(now)
    nx, ny = REGION_GRID[region]
    params = urlencode(
        {
            "serviceKey": unquote(service_key),
            "pageNo": 1,
            "numOfRows": 96,
            "dataType": "JSON",
            "base_date": issue.strftime("%Y%m%d"),
            "base_time": issue.strftime("%H%M"),
            "nx": nx,
            "ny": ny,
        }
    )
    try:
        # URL의 키가 HTTP 클라이언트 요청 로그에 출력되지 않도록 표준 라이브러리를 사용함.
        with urlopen(f"{KMA_FORECAST_URL}?{params}", timeout=3) as response:
            payload = json.load(response)
    except (URLError, OSError, HTTPException, ValueError):  # HTTPException : 응답이 중간에 끊긴 경우
        return None
    return scene_from_forecast(payload, now)


async def read_garden_scene(region: Region, service_key: str) -> GardenScene | None:
    if not service_key:
        return None
    async with _region_locks[region]:
        cached = _cache.get(region)
        if cached is not None and cached[0] > monotonic():
            return cached[1]
        scene = await asyncio.to_thread(_fetch_forecast, region, service_key, datetime.now(SEOUL_TIME))
        ttl = FORECAST_TTL_SECONDS if scene is not None else UNAVAILABLE_TTL_SECONDS
        _cache[region] = (monotonic() + ttl, scene)
        return scene


class GardenWeatherService:
    async def read(self, region: Region) -> GardenWeatherResponse:
        service_key = config.DATA_GO_KR_SERVICE_KEY.get_secret_value()
        return GardenWeatherResponse(scene=await read_garden_scene(region, service_key))
