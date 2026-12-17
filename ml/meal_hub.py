"""식단 분류 모델 파일과 설명서를 허깅페이스 비공개 저장소에 보관 (REQ-FOOD-001).

실행 (레포 루트에서, 자세한 건 ml/README.md "식단 모델 보관"):
    HF_HOME=~/.cache/huggingface uv run --env-file envs/.local.env --group ml --group app python -m ml.meal_hub
    기본은 미리 보기. 실제로 올리려면 끝에 --upload

흐름: 파일 SHA-256이 정해 둔 버전과 같은지 → (--upload면) 올리는 순서는 ml.hf_hub 공통부
      (비공개 확인, 같은 태그 없음, 커밋 하나로 올림, 다시 받아 해시 비교, 같을 때만 버전 태그)
- 서비스는 이 저장소를 읽지 않음. 서버 모델 파일은 지금처럼 ml_models/에 따로 둠
- torch를 쓰는 ml.meal_train을 import하지 않음 → CI test-ml(torch 없음)에서도 테스트가 돎
"""

import argparse
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from huggingface_hub import HfApi

from ai_worker.core import default_logger as logger
from ml import hf_hub
from ml.hf_hub import CARD_FILE, ENV_UPLOAD_TOKEN, connect_hub, sha256_of

ENV_MODEL_PATH: Final = "MEAL_DEPLOYED_MODEL_PATH"  # ml.meal_train과 같은 키
ENV_REPO_ID: Final = "MEAL_HUB_REPO_ID"

MODEL_FILE: Final = "linear_head.pt"


MealHubError = hf_hub.HubUploadError  # 사용자에게 그대로 보여 줄 문장. 공통부와 같은 오류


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


def run(
    environ: Mapping[str, str],
    is_upload: bool,
    release: Release | None = None,
    connect: Callable[[str], HfApi] | None = None,
) -> None:
    release = release or RELEASE
    settings = read_settings(environ, is_upload)
    files = read_files(settings.model_path, release)
    hf_hub.log_preview(files, settings.repo_id, release.version, ENV_REPO_ID)
    if not is_upload:
        logger.info("미리 보기라 올리지 않았어요. 올리려면 --upload를 붙여 주세요")
        return
    hf_hub.upload(connect or connect_hub, settings.token, settings.repo_id, files, release.version, ENV_REPO_ID)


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
