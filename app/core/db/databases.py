from fastapi import FastAPI
from tortoise import Tortoise
from tortoise.contrib.fastapi import register_tortoise

from app.core import config

TORTOISE_APP_MODELS = [
    "aerich.models",
    "app.models.users",
    "app.models.account_deletion_requests",
    "app.models.admin_role_events",
    "app.models.admin_access_logs",
    "app.models.user_consents",
    "app.models.health_profiles",
    "app.models.checkup_records",
    "app.models.risk_predictions",
    "app.models.health_logs",
    "app.models.recommendations",
    "app.models.llm_usage_logs",
    "app.models.recommendation_feedbacks",
    "app.models.challenge_templates",
    "app.models.pairs",
    "app.models.challenges",
    "app.models.challenge_participants",
    "app.models.challenge_checks",
    "app.models.drop_transactions",
    "app.models.cheers",
    "app.models.gardens",
    "app.models.game_levels",
    "app.models.foods",
    "app.models.meals",
    "app.models.meal_labels",
    "app.models.food_candidates",
    "app.models.chat_messages",
    "app.models.push_subscriptions",
    "app.models.notification_settings",
    "app.models.usage_counts",
]

TORTOISE_ORM = {
    "connections": {
        "default": {
            "engine": "tortoise.backends.mysql",
            "dialect": "asyncmy",
            "credentials": {
                "host": config.DB_HOST,
                "port": config.DB_PORT,
                "user": config.DB_USER,
                "password": config.DB_PASSWORD,
                "database": config.DB_NAME,
                "connect_timeout": config.DB_CONNECT_TIMEOUT,
                "maxsize": config.DB_CONNECTION_POOL_MAXSIZE,
            },
        },
    },
    "apps": {
        "models": {
            "models": TORTOISE_APP_MODELS,
        },
    },
    "timezone": "Asia/Seoul",
}


def initialize_tortoise(app: FastAPI) -> None:
    Tortoise.init_models(TORTOISE_APP_MODELS, "models")
    register_tortoise(app, config=TORTOISE_ORM)
