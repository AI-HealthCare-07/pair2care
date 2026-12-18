from fastapi import FastAPI
from fastapi.responses import ORJSONResponse

from app.apis.v1 import v1_routers
from app.core import config
from app.core.config import Env
from app.core.db.databases import initialize_tortoise
from app.core.exceptions import register_exception_handlers


def docs_urls(env: Env) -> dict[str, str | None]:
    """API 문서(Swagger, ReDoc, openapi.json)는 로컬에서만 엶. 운영 서버(dev, prod)에선 누구나 API 목록을 보지 않게 끔."""
    if env == Env.LOCAL:
        return {"docs_url": "/api/docs", "redoc_url": "/api/redoc", "openapi_url": "/api/openapi.json"}
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}


app = FastAPI(default_response_class=ORJSONResponse, **docs_urls(config.ENV))
initialize_tortoise(app)
register_exception_handlers(app)

app.include_router(v1_routers)
