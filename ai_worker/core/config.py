import zoneinfo
from dataclasses import field

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="allow")

    # 기본값은 로컬 기준("localhost", 6379)으로 두고,
    # .env나 Docker Compose 환경변수에 REDIS_HOST="redis"가 있으면 자동으로 덮어씀
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379

    # 워커 이름(Consumer 이름). 비워 두면 호스트명을 씀 → 워커가 여러 대여도 이름이 겹치지 않음
    WORKER_NAME: str = ""

    # 식단 분류 모델 체크포인트 (#175, compose가 ./ml_models를 /app/ml_models로 읽기 전용 연결)
    MEAL_MODEL_PATH: str = "/app/ml_models/meal/linear_head.pt"
    # 백본(facebook/dinov3-vits16-pretrain-lvd1689m) Hugging Face 커밋. v1 체크포인트가 539장 0.853을 재현했고, v2(ml/meal_train.py)도 이 버전으로 학습함
    # 서버마다 다른 값이 아니라 체크포인트에 묶인 값이라 env 예시엔 안 둠. 체크포인트를 바꾸면 같이 바꾸기
    MEAL_BACKBONE_REVISION: str = "114c1379950215c8b35dfcd4e90a5c251dde0d32"

    TIMEZONE: zoneinfo.ZoneInfo = field(default_factory=lambda: zoneinfo.ZoneInfo("Asia/Seoul"))
