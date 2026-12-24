from fastapi import APIRouter

from app.apis.v1.admin_routers import admin_router
from app.apis.v1.auth_routers import auth_router
from app.apis.v1.challenge_routers import challenge_router
from app.apis.v1.challenge_template_routers import challenge_template_router
from app.apis.v1.chat_routers import chat_router
from app.apis.v1.checkup_record_routers import checkup_record_router
from app.apis.v1.dashboard_routers import dashboard_router
from app.apis.v1.drop_routers import drop_router
from app.apis.v1.event_routers import event_router
from app.apis.v1.food_routers import food_router
from app.apis.v1.game_routers import game_router
from app.apis.v1.garden_routers import garden_router
from app.apis.v1.health_log_routers import health_log_router
from app.apis.v1.health_profile_routers import health_profile_router
from app.apis.v1.health_routers import health_router
from app.apis.v1.meal_routers import meal_router
from app.apis.v1.notification_setting_routers import notification_setting_router
from app.apis.v1.pair_routers import pair_router
from app.apis.v1.push_subscription_routers import push_subscription_router
from app.apis.v1.recommendation_routers import recommendation_router
from app.apis.v1.risk_prediction_routers import risk_prediction_router
from app.apis.v1.usage_routers import usage_router
from app.apis.v1.user_routers import user_router

v1_routers = APIRouter(prefix="/api/v1")
v1_routers.include_router(auth_router)
v1_routers.include_router(user_router)
v1_routers.include_router(challenge_template_router)
v1_routers.include_router(challenge_router)
v1_routers.include_router(drop_router)
v1_routers.include_router(recommendation_router)
v1_routers.include_router(health_profile_router)
v1_routers.include_router(health_log_router)
v1_routers.include_router(dashboard_router)
v1_routers.include_router(risk_prediction_router)
v1_routers.include_router(checkup_record_router)
v1_routers.include_router(event_router)
v1_routers.include_router(meal_router)
v1_routers.include_router(food_router)
v1_routers.include_router(pair_router)
v1_routers.include_router(chat_router)
v1_routers.include_router(admin_router)
v1_routers.include_router(push_subscription_router)
v1_routers.include_router(notification_setting_router)
v1_routers.include_router(health_router)
v1_routers.include_router(garden_router)
v1_routers.include_router(game_router)
v1_routers.include_router(usage_router)
