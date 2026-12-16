"""식단 분류 모델 파일과 설명서를 허깅페이스 비공개 저장소에 보관 (REQ-FOOD-001).

실행 (레포 루트에서, 자세한 건 ml/README.md "식단 모델 보관"):
    HF_HOME=~/.cache/huggingface uv run --env-file envs/.local.env --group ml --group app python -m ml.meal_hub
    기본은 미리 보기. 실제로 올리려면 끝에 --upload

흐름: 파일 SHA-256이 정해 둔 버전과 같은지 → (--upload면) 저장소가 비공개인지, 같은 태그가 없는지
      → 커밋 하나로 올림 → 그 커밋을 다시 받아 해시 비교 → 같을 때만 버전 태그
- 저장소는 사람이 웹에서 비공개로 먼저 만듦 (토큰 권한을 저장소 하나로 좁히려고). 여기서는 만들지 않음
- 서비스는 이 저장소를 읽지 않음. 서버 모델 파일은 지금처럼 ml_models/에 따로 둠
- torch를 쓰는 ml.meal_train을 import하지 않음 → CI test-ml(torch 없음)에서도 테스트가 돎
"""

import argparse
import hashlib
import os
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Final

from huggingface_hub import CommitOperationAdd, HfApi
from huggingface_hub.errors import RepositoryNotFoundError

from ai_worker.core import default_logger as logger

ENV_MODEL_PATH: Final = "MEAL_DEPLOYED_MODEL_PATH"  # ml.meal_train과 같은 키
ENV_REPO_ID: Final = "MEAL_HUB_REPO_ID"
ENV_UPLOAD_TOKEN: Final = "HF_UPLOAD_TOKEN"  # HF_TOKEN(읽기)과 따로. 없을 때 HF_TOKEN으로 대신하지 않음

MODEL_FILE: Final = "linear_head.pt"
CARD_FILE: Final = "README.md"  # 허깅페이스가 저장소 첫 화면에 보여 주는 이름


class MealHubError(RuntimeError):
    """사용자에게 그대로 보여 줄 문장. 토큰과 PC 경로를 넣지 않음"""


@dataclass(frozen=True)
class HubSettings:
    model_path: Path
    repo_id: str  # 미리 보기에서는 빈 값일 수 있음
    token: str = field(repr=False)


def read_settings(environ: Mapping[str, str], is_upload: bool) -> HubSettings:
    """env를 읽음. 미리 보기는 모델 파일만, 업로드는 저장소와 업로드 토큰까지 필요"""
    values = {name: environ.get(name, "").strip() for name in (ENV_MODEL_PATH, ENV_REPO_ID, ENV_UPLOAD_TOKEN)}
    required = tuple(values) if is_upload else (ENV_MODEL_PATH,)
    if missing := [name for name in required if not values[name]]:
        raise MealHubError(f"env가 없어요: {', '.join(missing)} (envs/example.local.env 참고)")
    return HubSettings(Path(values[ENV_MODEL_PATH]), values[ENV_REPO_ID], values[ENV_UPLOAD_TOKEN])


@dataclass(frozen=True)
class Release:
    """올릴 버전. 해시와 백본은 docs/meal-model-evaluation.md와 같은 값.

    워커의 MEAL_BACKBONE_REVISION을 쓰지 않음 : 서버 모델을 바꾸면 같이 바뀌는 값이라 지난 버전 설명과 어긋남
    """

    version: str  # 태그 이름 = meals.model_version
    model_sha256: str
    backbone_revision: str
    card_path: Path


RELEASE: Final = Release(
    version="food-cls-v2",
    model_sha256="5e085d79e0155b21d97c467d065b839dc6d2c4ac9ee97ae5714963d6c5b02ef6",
    backbone_revision="114c1379950215c8b35dfcd4e90a5c251dde0d32",
    card_path=Path(__file__).parent / "model_cards" / "food-cls-v2.md",
)


def sha256_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def read_files(model_path: Path, release: Release) -> dict[str, bytes]:
    """올릴 파일 2개 (저장소 안 이름 → 내용). 폴더째 올리지 않아 사진이나 split.csv가 섞이지 않음.

    한 번 읽은 바이트를 확인하고 그대로 올림 (확인과 업로드 사이에 파일이 바뀌지 않게)
    """
    try:
        model = model_path.read_bytes()
    except OSError:  # 글에 PC 경로가 들어 있어 env 이름만 말함
        raise MealHubError(f"모델 파일을 읽지 못했어요 ({ENV_MODEL_PATH} 확인)") from None
    if sha256_of(model) != release.model_sha256:
        raise MealHubError(f"{release.version} 파일이 아니에요. SHA-256이 달라요 ({ENV_MODEL_PATH} 확인)")
    try:
        card = release.card_path.read_bytes()
    except OSError:
        raise MealHubError(f"모델 설명서를 읽지 못했어요 (ml/model_cards/{release.card_path.name})") from None
    return {MODEL_FILE: model, CARD_FILE: card}


def connect_hub(token: str) -> HfApi:
    return HfApi(token=token)


def check_private_repo(hub: HfApi, repo_id: str) -> None:
    """비공개라고 확인될 때만 통과 (학습 사진 라이선스가 확인되지 않아 공개하지 않음). 값이 없어도 멈춤"""
    try:
        is_private = hub.repo_info(repo_id).private
    except RepositoryNotFoundError:
        raise MealHubError(f"저장소가 없거나 토큰에 권한이 없어요 ({ENV_REPO_ID}, {ENV_UPLOAD_TOKEN} 확인)") from None
    if is_private is not True:
        raise MealHubError("저장소가 비공개인지 확인되지 않아 올리지 않았어요. 웹에서 Private으로 바꿔 주세요")


def tag_commits(hub: HfApi, repo_id: str) -> dict[str, str]:
    """태그 이름 → 가리키는 커밋"""
    return {tag.name: tag.target_commit for tag in hub.list_repo_refs(repo_id).tags}


def check_uploaded(hub: HfApi, repo_id: str, commit: str, files: Mapping[str, bytes]) -> None:
    """방금 올린 커밋을 새로 받아 해시를 비교 (force_download: 캐시에 있던 파일로 통과하지 않게)"""
    with TemporaryDirectory() as folder:
        for name, content in files.items():
            path = hub.hf_hub_download(repo_id, name, revision=commit, local_dir=folder, force_download=True)
            if sha256_of(Path(path).read_bytes()) != sha256_of(content):
                raise MealHubError(f"다시 받은 {name}이 올린 파일과 달라요. 태그는 붙이지 않았어요")


def publish(hub: HfApi, repo_id: str, files: Mapping[str, bytes], version: str) -> None:
    check_private_repo(hub, repo_id)
    if version in tag_commits(hub, repo_id):
        raise MealHubError(f"{version} 태그가 이미 있어요. 올린 버전은 덮어쓰지 않으니 웹에서 확인해 주세요")
    operations = [CommitOperationAdd(path_in_repo=name, path_or_fileobj=content) for name, content in files.items()]
    # 내용이 같은 파일을 다시 올리면 새 커밋 없이 지금 커밋이 돌아옴 → 태그 전에 실패했으면 다시 실행하면 됨
    commit = hub.create_commit(repo_id, operations, commit_message=f"{version} 모델 파일과 설명서").oid
    check_uploaded(hub, repo_id, commit, files)
    hub.create_tag(repo_id, tag=version, revision=commit)
    if tag_commits(hub, repo_id).get(version) != commit:
        raise MealHubError(f"{version} 태그가 방금 올린 커밋을 가리키지 않아요. 웹에서 확인해 주세요")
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


def log_preview(files: Mapping[str, bytes], repo_id: str, version: str) -> None:
    logger.info("저장소 %s, 태그 %s", repo_id or f"(없음, {ENV_REPO_ID})", version)
    for name, content in files.items():
        logger.info("올릴 파일 %s, %d바이트, SHA-256 %s", name, len(content), sha256_of(content))


def run(
    environ: Mapping[str, str],
    is_upload: bool,
    release: Release | None = None,
    connect: Callable[[str], HfApi] | None = None,
) -> None:
    release = release or RELEASE
    settings = read_settings(environ, is_upload)
    files = read_files(settings.model_path, release)
    log_preview(files, settings.repo_id, release.version)
    if not is_upload:
        logger.info("미리 보기라 올리지 않았어요. 올리려면 --upload를 붙여 주세요")
        return
    # 라이브러리 경고는 파이썬이 PC 경로와 함께 찍으므로 모아서 개수만 알림
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            publish((connect or connect_hub)(settings.token), settings.repo_id, files, release.version)
        except MealHubError:
            raise
        except Exception as error:  # noqa: BLE001 - 원래 글에는 토큰이나 PC 경로가 들어 있을 수 있어 종류만 남김
            raise MealHubError(failure_message(error)) from None
    if caught:
        logger.warning("허깅페이스 라이브러리 경고 %d개. 웹에서 설명서가 제대로 보이는지 확인해 주세요", len(caught))


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="식단 분류 모델을 허깅페이스 비공개 저장소에 보관")
    parser.add_argument("--upload", action="store_true", help="실제로 올림 (없으면 미리 보기)")
    is_upload = parser.parse_args(arguments).upload
    try:
        run(os.environ, is_upload)
    except MealHubError as error:
        logger.error("%s", error)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
