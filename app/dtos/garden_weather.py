from enum import StrEnum

from pydantic import BaseModel


class GardenScene(StrEnum):
    CLEAR = "clear"
    CLOUDY = "cloudy"
    RAIN = "rain"
    SNOW = "snow"


class GardenWeatherResponse(BaseModel):
    scene: GardenScene | None
