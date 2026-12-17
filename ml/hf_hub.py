"""허깅페이스 비공개 저장소에 모델 파일을 버전 태그로 보관하는 공통부.

쓰는 곳: ml.meal_hub (식단 분류), ml.management_hub (관리 지수). 무엇을 올릴지는 각 파일이 정하고, 여기는 올리는 순서만 맡음.

흐름: 저장소가 비공개인지 → 같은 태그가 없는지 → 커밋 하나로 올림 → 그 커밋을 다시 받아 해시 비교 → 같을 때만 버전 태그
- 저장소는 사람이 웹에서 비공개로 먼저 만듦 (토큰 권한을 저장소 하나로 좁히려고). 여기서는 만들지 않음
- 오류 글에는 토큰과 PC 경로를 넣지 않음 (오류 종류, HTTP 상태 코드, env 이름만)
"""

import hashlib
import warnings
from collections.abc import Callable, Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Final

from huggingface_hub import CommitOperationAdd, HfApi
from huggingface_hub.errors import RepositoryNotFoundError

from ai_worker.core import default_logger as logger

ENV_UPLOAD_TOKEN: Final = "HF_UPLOAD_TOKEN"  # HF_TOKEN(읽기)과 따로. 없을 때 HF_TOKEN으로 대신하지 않음
CARD_FILE: Final = "README.md"  # 허깅페이스가 저장소 첫 화면에 보여 주는 이름


class HubUploadError(RuntimeError):
    """사용자에게 그대로 보여 줄 문장. 토큰과 PC 경로를 넣지 않음"""


def sha256_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def connect_hub(token: str) -> HfApi:
    return HfApi(token=token)


def check_private_repo(hub: HfApi, repo_id: str, repo_env: str) -> None:
    """비공개라고 확인될 때만 통과. 값이 없어도 멈춤"""
    try:
        is_private = hub.repo_info(repo_id).private
    except RepositoryNotFoundError:
        raise HubUploadError(f"저장소가 없거나 토큰에 권한이 없어요 ({repo_env}, {ENV_UPLOAD_TOKEN} 확인)") from None
    if is_private is not True:
        raise HubUploadError("저장소가 비공개인지 확인되지 않아 올리지 않았어요. 웹에서 Private으로 바꿔 주세요")


def tag_commits(hub: HfApi, repo_id: str) -> dict[str, str]:
    """태그 이름 → 가리키는 커밋"""
    return {tag.name: tag.target_commit for tag in hub.list_repo_refs(repo_id).tags}


def check_uploaded(hub: HfApi, repo_id: str, commit: str, files: Mapping[str, bytes]) -> None:
    """방금 올린 커밋을 새로 받아 해시를 비교 (force_download: 캐시에 있던 파일로 통과하지 않게)"""
    with TemporaryDirectory() as folder:
        for name, content in files.items():
            path = hub.hf_hub_download(repo_id, name, revision=commit, local_dir=folder, force_download=True)
            if sha256_of(Path(path).read_bytes()) != sha256_of(content):
                raise HubUploadError(f"다시 받은 {name}이 올린 파일과 달라요. 태그는 붙이지 않았어요")


def publish(hub: HfApi, repo_id: str, files: Mapping[str, bytes], version: str, repo_env: str) -> None:
    check_private_repo(hub, repo_id, repo_env)
    if version in tag_commits(hub, repo_id):
        raise HubUploadError(f"{version} 태그가 이미 있어요. 올린 버전은 덮어쓰지 않으니 웹에서 확인해 주세요")
    operations = [CommitOperationAdd(path_in_repo=name, path_or_fileobj=content) for name, content in files.items()]
    # 내용이 같은 파일을 다시 올리면 새 커밋 없이 지금 커밋이 돌아옴 → 태그 전에 실패했으면 다시 실행하면 됨
    commit = hub.create_commit(repo_id, operations, commit_message=f"{version} 모델 파일과 설명서").oid
    check_uploaded(hub, repo_id, commit, files)
    hub.create_tag(repo_id, tag=version, revision=commit)
    if tag_commits(hub, repo_id).get(version) != commit:
        raise HubUploadError(f"{version} 태그가 방금 올린 커밋을 가리키지 않아요. 웹에서 확인해 주세요")
    logger.info("올렸어요: 저장소 %s, 태그 %s, 커밋 %s", repo_id, version, commit)


def failure_message(error: Exception) -> str:
    """오류 종류와 HTTP 상태 코드만 말함"""
    status_code = getattr(getattr(error, "response", None), "status_code", None)
    kind = type(error).__name__ if status_code is None else f"{type(error).__name__}, HTTP {status_code}"
    if status_code in (401, 403):
        return f"허깅페이스가 거절했어요 ({kind}). 토큰과 쓰기 권한을 확인해 주세요 ({ENV_UPLOAD_TOKEN})"
    return (
        f"허깅페이스에 올리다가 실패했어요 ({kind}). 다시 실행해 주세요. "
        "태그가 이미 있다고 나오면 웹에서 파일과 태그를 확인해 주세요"
    )


def log_preview(files: Mapping[str, bytes], repo_id: str, version: str, repo_env: str) -> None:
    logger.info("저장소 %s, 태그 %s", repo_id or f"(없음, {repo_env})", version)
    for name, content in files.items():
        logger.info("올릴 파일 %s, %d바이트, SHA-256 %s", name, len(content), sha256_of(content))


def upload(
    connect: Callable[[str], HfApi],
    token: str,
    repo_id: str,
    files: Mapping[str, bytes],
    version: str,
    repo_env: str,
) -> None:
    """연결부터 태그까지. 라이브러리 오류와 경고는 토큰, PC 경로가 섞일 수 있어 종류와 개수만 알림"""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            publish(connect(token), repo_id, files, version, repo_env)
        except HubUploadError:
            raise
        except Exception as error:  # noqa: BLE001 - 원래 글에는 토큰이나 PC 경로가 들어 있을 수 있어 종류만 남김
            raise HubUploadError(failure_message(error)) from None
    if caught:
        logger.warning("허깅페이스 라이브러리 경고 %d개. 웹에서 설명서가 제대로 보이는지 확인해 주세요", len(caught))
