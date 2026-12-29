# 공통 틀은 `import ai_worker.chatbot.tools`로 Tool을 다 불러와 TOOLS에 등록함. 새 Tool 파일은 여기에 한 줄 더함
from ai_worker.chatbot.tools import (  # noqa: F401
    challenge_progress,
    daily_action,
    food_facts,
    health_criteria,
    meal_record,
    national_stats,
    nutrient_guide,
    record_review,
    risk_explain,
    survey_answers,
)
