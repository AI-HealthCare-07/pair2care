"""관리 지수 모델(당뇨, 고혈압 서버 JSON)과 설명서를 허깅페이스 비공개 저장소에 보관.

실행 (레포 루트에서, 자세한 건 ml/README.md "관리 지수 모델 보관"):
    HF_HOME=~/.cache/huggingface uv run --env-file envs/.local.env --group ml --group app python -m ml.management_hub
    기본은 미리 보기. 실제로 올리려면 끝에 --upload

흐름: 레포의 서버 JSON 2개가 정해 둔 버전(해시, model_version)과 같은지 → (--upload면) ml.hf_hub 공통부로 올림
- 두 질환을 커밋 하나로 올리고 태그 하나(RELEASE.version, 지금 v4)를 붙임. 같은 학습 실행에서 나온 한 묶음이라서
- 보관과 버전 확인용. 서버는 이 저장소를 읽지 않고 지금처럼 레포의 model_files/ JSON을 읽음
- 해시는 줄바꿈을 LF로 맞춘 내용으로 비교하고 그 내용을 올림 (Windows는 파일을 CRLF로 꺼내서, LF로 맞추면 GitHub, 서버와 같은 내용)
"""

import argparse
import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from huggingface_hub import HfApi

from ai_worker.core import default_logger as logger
from ml import hf_hub
from ml.hf_hub import CARD_FILE, ENV_UPLOAD_TOKEN, HubUploadError, connect_hub, sha256_of

ENV_REPO_ID: Final = "MANAGEMENT_HUB_REPO_ID"
MODEL_DIR: Final = Path(__file__).parents[1] / "app" / "services" / "prediction" / "model_files"


@dataclass(frozen=True)
class HubSettings:
    repo_id: str  # 미리 보기에서는 빈 값일 수 있음
    token: str = field(repr=False)


def read_settings(environ: Mapping[str, str], is_upload: bool) -> HubSettings:
    """미리 보기는 env가 필요 없음. 업로드는 저장소와 업로드 토큰이 필요"""
    values = {name: environ.get(name, "").strip() for name in (ENV_REPO_ID, ENV_UPLOAD_TOKEN)}
    if is_upload and (missing := [name for name, value in values.items() if not value]):
        raise HubUploadError(f"env가 없어요: {', '.join(missing)} (envs/example.local.env 참고)")
    return HubSettings(values[ENV_REPO_ID], values[ENV_UPLOAD_TOKEN])


@dataclass(frozen=True)
class ModelFile:
    name: str  # model_files/ 안 이름 = 저장소 안 이름
    sha256: str  # 줄바꿈을 LF로 맞춘 내용의 해시 (= git에 저장된 내용)
    model_version: str  # JSON 안 model_version


@dataclass(frozen=True)
class Release:
    """올릴 버전. 해시는 그 버전 model_files/ 내용(줄바꿈 LF), 숫자는 설명서에"""

    version: str  # 태그 이름
    files: tuple[ModelFile, ...]
    card_path: Path


RELEASE: Final = Release(
    version="v4",
    files=(
        ModelFile(
            "diabetes.json", "f00b113f93a9ef3e620005aeea01b7bee96dc50e4d5f40528d9be5974173a1bb", "diabetes_risk:v4"
        ),
        ModelFile(
            "hypertension.json",
            "b7dd1c9380a31e7ca9cec82685a73c8ed1681457a9e520785f2741ac5f047fc2",
            "hypertension_risk:v4",
        ),
    ),
    card_path=Path(__file__).parent / "model_cards" / "management-index-v4.md",
)


def to_lf(content: bytes) -> bytes:
    return content.replace(b"\r\n", b"\n")


def read_files(model_dir: Path, release: Release) -> dict[str, bytes]:
    """올릴 파일 (저장소 안 이름 → 내용). 서버 JSON 2개와 설명서만. archive/ 옛 버전은 올리지 않음.

    한 번 읽은 바이트를 확인하고 그대로 올림 (확인과 업로드 사이에 파일이 바뀌지 않게)
    """
    files: dict[str, bytes] = {}
    for model in release.files:
        try:
            content = to_lf((model_dir / model.name).read_bytes())
        except OSError:
            raise HubUploadError(f"{model.name}을 읽지 못했어요 (레포 루트에서 실행했는지 확인)") from None
        if sha256_of(content) != model.sha256:
            raise HubUploadError(f"{model.name}이 {release.version} 파일이 아니에요. SHA-256이 달라요")
        try:
            model_version = json.loads(content).get("model_version")
        except ValueError:
            raise HubUploadError(f"{model.name}을 JSON으로 읽지 못했어요") from None
        if model_version != model.model_version:
            raise HubUploadError(f"{model.name}의 model_version이 {model.model_version}이 아니에요")
        files[model.name] = content
    try:
        files[CARD_FILE] = to_lf(release.card_path.read_bytes())
    except OSError:
        raise HubUploadError(f"모델 설명서를 읽지 못했어요 (ml/model_cards/{release.card_path.name})") from None
    return files


def run(
    environ: Mapping[str, str],
    is_upload: bool,
    release: Release | None = None,
    connect: Callable[[str], HfApi] | None = None,
    model_dir: Path | None = None,
) -> None:
    release = release or RELEASE
    settings = read_settings(environ, is_upload)
    files = read_files(model_dir or MODEL_DIR, release)
    hf_hub.log_preview(files, settings.repo_id, release.version, ENV_REPO_ID)
    if not is_upload:
        logger.info("미리 보기라 올리지 않았어요. 올리려면 --upload를 붙여 주세요")
        return
    hf_hub.upload(connect or connect_hub, settings.token, settings.repo_id, files, release.version, ENV_REPO_ID)


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="관리 지수 모델을 허깅페이스 비공개 저장소에 보관")
    parser.add_argument("--upload", action="store_true", help="실제로 올림 (없으면 미리 보기)")
    is_upload = parser.parse_args(arguments).upload
    try:
        run(os.environ, is_upload)
    except HubUploadError as error:
        logger.error("%s", error)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
