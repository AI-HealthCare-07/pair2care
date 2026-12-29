"""식단 사진 저장소 (api.md 10-1 "사진 저장소", 12/4 확정). 운영은 Cloudflare R2, 로컬은 디스크.

운영·로컬 차이는 이 파일 안에서만. 모두 동기 함수 (boto3가 동기):
FastAPI는 run_in_threadpool, 워커는 asyncio.to_thread로 부름 (12/8 현지님 합의).
  - put(user_id, image_bytes, extension) → 새 키 `meals/{user_id}/{uuid hex}.{jpg|png|webp}`
  - get(key) → 바이트. 객체가 없으면 로컬·R2 모두 FileNotFoundError, 그 밖의 R2 오류는 그대로 올림
  - signed_url(key) → R2는 10분 서명 URL, 로컬은 /api/v1/media/{키} (그 주소를 받는 라우터는 다음 작업)
  - delete(key) → 없어도 오류 아님 / delete_user(user_id) → meals/{user_id}/ 아래 전부

키는 형식 전체가 맞을 때만 받음(경로 탈출 방지). 로컬은 실제 경로가 저장 폴더 안인지도 확인(링크로 빠져나가는 것 방지).
비밀 키·서명 URL·사진 바이트는 로그에 남기지 않음 (서명 URL은 10분 동안 그대로 쓸 수 있는 값).
설정은 서버 시작 때 Config가 검사함 (app/core/config.py check_meal_storage, 운영은 r2만).
여기서 처음 쓸 때 한 번 더 보는 건 방어용: 시작 뒤 config 값을 바꾸면 검증이 다시 돌지 않음.
"""

import os
import re
import shutil
import tempfile
import threading
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Final

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from app.core import config
from app.core.config import MEAL_STORAGE_LOCAL, MEAL_STORAGE_R2, R2_ENDPOINT_ERROR, is_r2_endpoint

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client  # 타입 검사 전용 (dev 그룹 boto3-stubs[s3], 운영 이미지엔 없음)

LOCAL: Final = MEAL_STORAGE_LOCAL
R2: Final = MEAL_STORAGE_R2
# 사전 점검(Pillow가 읽은 실제 형식)에서 넘어오는 확장자 → 저장할 때 Content-Type
CONTENT_TYPES: Final = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
KEY_PATTERN: Final = re.compile(r"meals/[1-9][0-9]*/[0-9a-f]{32}\.(?:jpg|png|webp)")
LOCAL_URL_PREFIX: Final = "/api/v1/media/"
SIGNED_URL_SECONDS: Final = 600  # 응답 image_url 서명 URL 10분 (api.md 10-1)
# R2 요청은 1번만 시도 (botocore total_max_attempts는 처음 포함 → boto3 자체 재시도 0번, 12/9 현지님 협의)
# 다시 시도는 부르는 쪽이 함: 워커는 작업 전체를 최대 3번(run_with_retry), FastAPI 업로드는 실패하면 사용자가 다시 올림
# (워커가 죽어 메시지가 다시 배달되면 그 횟수만큼 더 곱해짐)
# 시간 제한은 "연결 맺기"와 "응답 조각 사이 대기" 각각의 한도라서 둘을 더한 값이 요청 전체의 최대 시간은 아님
# (DNS 조회는 제한 밖, 주소가 여러 개면 연결 제한이 주소마다, 데이터가 조금씩 계속 오면 읽기가 길어질 수 있음)
# 부르는 쪽 시간 제한(asyncio.timeout + to_thread 등)은 기다림만 끊고, 이미 돌고 있는 boto3 요청은 멈추지 못함
# → 그 스레드는 위 소켓 한도까지 계속 돌고, put은 시간 초과로 실패 처리된 뒤에도 실제로 저장될 수 있음
#   (다시 올리면 새 키라 앞의 것은 주인 없는 사진 → 정리 작업 대상, 이 파일 범위 밖)
R2_MAX_ATTEMPTS: Final = 1
R2_CONNECT_TIMEOUT_SECONDS: Final = 5
R2_READ_TIMEOUT_SECONDS: Final = 30


class MealStorageConfigError(RuntimeError):
    """MEAL_STORAGE 값이 틀렸거나 R2 설정이 비었거나 R2_ENDPOINT가 https 주소가 아님. 시작 검사를 지난 뒤 값이 바뀐 경우 (값은 문구에 넣지 않음)."""


class MealStorageDeleteError(RuntimeError):
    """R2 일괄 삭제에서 일부를 못 지움 (응답은 200이어도 Errors에 실패가 옴). 부르는 쪽이 경고 로그."""


_r2_lock = threading.Lock()
_r2_client: "S3Client | None" = None


def put(user_id: int, image_bytes: bytes, extension: str) -> str:
    """사진을 새 키로 저장하고 키를 돌려줌 (meals.image_url에 저장할 값)."""
    if extension not in CONTENT_TYPES:
        raise ValueError("사진 확장자는 jpg, png, webp만 받아요.")
    key = f"{user_prefix(user_id)}{uuid.uuid4().hex}.{extension}"
    if storage_mode() == LOCAL:
        local_put(key, image_bytes)
    else:
        r2_client().put_object(Bucket=config.R2_BUCKET, Key=key, Body=image_bytes, ContentType=CONTENT_TYPES[extension])
    return key


def get(key: str) -> bytes:
    """사진 바이트. 객체가 없을 때만 FileNotFoundError, 버킷 없음·권한·접속 오류는 원래 예외 그대로."""
    check_key(key)
    if storage_mode() == LOCAL:
        return local_path(key).read_bytes()
    try:
        response = r2_client().get_object(Bucket=config.R2_BUCKET, Key=key)
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "NoSuchKey":
            raise FileNotFoundError(f"식단 사진이 없어요: {key}") from error
        raise
    body = response["Body"]
    try:
        return body.read()
    finally:
        body.close()


def signed_url(key: str) -> str:
    """응답에 넣을 주소. 로그에 남기지 말 것 (R2는 10분 동안 그대로 쓸 수 있음)."""
    check_key(key)
    if storage_mode() == LOCAL:
        return f"{LOCAL_URL_PREFIX}{key}"
    return r2_client().generate_presigned_url(
        "get_object", Params={"Bucket": config.R2_BUCKET, "Key": key}, ExpiresIn=SIGNED_URL_SECONDS
    )


def delete(key: str) -> None:
    check_key(key)
    if storage_mode() == LOCAL:
        local_path(key).unlink(missing_ok=True)
        return
    r2_client().delete_object(Bucket=config.R2_BUCKET, Key=key)


def delete_user(user_id: int) -> None:
    """meals/{user_id}/ 아래 전부. R2는 목록 한 페이지(최대 1,000개) = 일괄 삭제 한 번(최대 1,000개)."""
    prefix = user_prefix(user_id)
    if storage_mode() == LOCAL:
        try:
            shutil.rmtree(local_path(prefix))
        except FileNotFoundError:
            pass
        return
    client = r2_client()
    failed_count = 0
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=config.R2_BUCKET, Prefix=prefix):
        keys = [item["Key"] for item in page.get("Contents", []) if item["Key"].startswith(prefix)]
        if not keys:
            continue
        response = client.delete_objects(
            Bucket=config.R2_BUCKET, Delete={"Objects": [{"Key": key} for key in keys], "Quiet": True}
        )
        failed_count += len(response.get("Errors", []))
    if failed_count:
        raise MealStorageDeleteError(f"식단 사진 {failed_count}개를 지우지 못했어요.")


def storage_mode() -> str:
    mode = config.MEAL_STORAGE
    if mode not in (LOCAL, R2):
        raise MealStorageConfigError("MEAL_STORAGE는 local 또는 r2여야 해요.")
    return mode


def r2_client() -> "S3Client":
    """R2 클라이언트를 처음 쓸 때 한 번만 만듦 (여러 스레드에서 같이 써도 됨, 만들 때만 잠금)."""
    global _r2_client
    with _r2_lock:
        if _r2_client is None:
            _r2_client = new_r2_client()
        return _r2_client


def reset_r2_client() -> None:
    """설정을 바꾼 뒤 클라이언트를 새로 만들게 (테스트용)."""
    global _r2_client
    with _r2_lock:
        _r2_client = None


def new_r2_client() -> "S3Client":
    """R2는 S3 호환 API라 boto3에 엔드포인트만 바꿔서 씀. region은 auto (Cloudflare 문서)."""
    missing = config.missing_r2_settings()  # 빈 값 판단은 시작 검사와 같은 규칙 한 곳
    if missing:
        raise MealStorageConfigError(f"R2 설정이 비어 있어요: {', '.join(missing)}")
    if not is_r2_endpoint(config.R2_ENDPOINT):  # https 규칙도 시작 검사와 같은 함수
        raise MealStorageConfigError(R2_ENDPOINT_ERROR)
    return boto3.client(
        "s3",
        endpoint_url=config.R2_ENDPOINT,
        aws_access_key_id=config.R2_ACCESS_KEY_ID,
        aws_secret_access_key=config.R2_SECRET_ACCESS_KEY.get_secret_value(),
        region_name="auto",
        config=BotoConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"total_max_attempts": R2_MAX_ATTEMPTS, "mode": "standard"},
            connect_timeout=R2_CONNECT_TIMEOUT_SECONDS,
            read_timeout=R2_READ_TIMEOUT_SECONDS,
        ),
    )


def check_key(key: str) -> None:
    if not KEY_PATTERN.fullmatch(key):  # fullmatch: `$`와 달리 끝 줄바꿈도 막음
        raise ValueError("식단 사진 키 형식이 아니에요.")


def user_prefix(user_id: int) -> str:
    """meals/{user_id}/ (끝 `/`까지 → meals/1/과 meals/12/가 섞이지 않음)."""
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("user_id는 양의 정수여야 해요.")
    return f"meals/{user_id}/"


def local_path(key: str) -> Path:
    """저장 폴더 안의 실제 경로. 중간에 링크가 끼어 있으면 ValueError.

    폴더 밖으로 나가는 링크뿐 아니라 안에서 다른 사용자 폴더를 가리키는 링크(meals/7 → meals/8)도 막음
    → 키에서 만든 경로와 링크를 따라간 실제 경로가 똑같아야 함 (키 형식 검사로 `..`는 이미 없음).
    """
    base = Path(config.MEAL_LOCAL_DIR).resolve()
    expected = base / key
    path = expected.resolve()
    if path != expected or not path.is_relative_to(base) or path == base:
        raise ValueError("식단 사진 저장 경로가 아니에요.")
    return path


def local_put(key: str, image_bytes: bytes) -> None:
    """같은 폴더의 임시 파일에 다 쓴 뒤 바꿔치기 → 중간에 실패해도 반쯤 쓴 사진이 안 남음."""
    target = local_path(key)
    target.parent.mkdir(parents=True, exist_ok=True)
    # 폴더를 만든 뒤 한 번 더 확인 (그 사이 링크로 바뀐 경우를 줄일 뿐, 검사와 쓰기 사이 틈은 남음.
    # 이 볼륨에 쓰는 건 fastapi·ai-worker뿐이라 받아들임)
    target = local_path(key)
    temp = tempfile.NamedTemporaryFile(dir=target.parent, prefix=".upload-", delete=False)
    try:
        with temp:
            temp.write(image_bytes)
        os.replace(temp.name, target)
    except BaseException:
        Path(temp.name).unlink(missing_ok=True)
        raise
