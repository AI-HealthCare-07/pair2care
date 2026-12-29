"""app/main.py: API 문서는 로컬에서만 열림 (12/18 보안 점검)."""

from app.core.config import Env
from app.main import docs_urls


def test_local_opens_docs() -> None:
    assert docs_urls(Env.LOCAL)["docs_url"] == "/api/docs"


def test_server_envs_close_all_docs() -> None:
    for env in Env:
        if env != Env.LOCAL:
            assert set(docs_urls(env).values()) == {None}
