from datetime import date, datetime
from uuid import UUID

from tortoise import BaseDBAsyncClient
from tortoise.exceptions import IntegrityError

from app.models.recommendation_feedbacks import FeedbackReason, RecommendationFeedback
from app.models.recommendations import GenerationStatus, Recommendation, RecommendationType
from app.models.users import User


class RecommendationRepository:
    @staticmethod
    async def daily(user_id: int, target_on: date) -> Recommendation | None:
        return await Recommendation.filter(
            user_id=user_id, rec_type=RecommendationType.DAILY_ACTION, target_on=target_on
        ).first()

    @staticmethod
    async def owned(user_id: int, recommendation_id: int) -> Recommendation | None:
        return await Recommendation.filter(id=recommendation_id, user_id=user_id).first()

    @staticmethod
    async def meal(user_id: int, meal_id: int) -> Recommendation | None:
        return await Recommendation.filter(
            user_id=user_id, rec_type=RecommendationType.MEAL_ALTERNATIVE, meal_id=meal_id
        ).first()

    @staticmethod
    async def prepare(
        conn: BaseDBAsyncClient,
        user_id: int,
        kind: RecommendationType,
        target_on: date,
        meal_id: int | None,
        task_id: UUID,
    ) -> tuple[Recommendation | None, bool, str]:
        """사용자 행을 잠그고 큐 등록이 끝날 때까지 중복 요청을 직렬화한다."""
        user = await User.filter(id=user_id).using_db(conn).select_for_update().first()
        if not user or not user.is_active:
            return None, False, "NOT_FOUND"
        filters = {"user_id": user_id, "rec_type": kind}
        if kind == RecommendationType.DAILY_ACTION:
            filters["target_on"] = target_on
        else:
            filters["meal_id"] = meal_id
        rec = await Recommendation.filter(**filters).using_db(conn).first()
        if rec is None:
            rec = await Recommendation.create(
                using_db=conn,
                user_id=user_id,
                rec_type=kind,
                target_on=target_on,
                meal_id=meal_id,
                task_id=task_id,
            )
            return rec, True, "NEW"
        if rec.status != GenerationStatus.FAILED:
            return rec, False, "EXISTS"
        if rec.retry_count >= 3:
            return rec, False, "LIMIT"
        rec.status = GenerationStatus.PENDING
        rec.task_id = task_id
        rec.content = None
        rec.sources = None
        rec.model = None
        rec.prompt_version = None
        await rec.save(using_db=conn)
        return rec, True, "RETRY"


class RecommendationFeedbackRepository:
    @staticmethod
    async def disliked_contents(user_id: int, target_on: date) -> list[str]:
        """target_on 전에 별로예요를 남긴 오늘의 한 가지 문장, 마지막으로 보여 준 지 오래된 순 (api.md 11-1).

        같은 문장에 여러 번 남겼으면 마지막에 저장한 의견만 봄
        """
        rows = (
            await Recommendation.filter(
                user_id=user_id,
                rec_type=RecommendationType.DAILY_ACTION,
                status=GenerationStatus.COMPLETED,
                target_on__lt=target_on,
            )
            .order_by("target_on")
            .values_list("content", "feedback__is_helpful", "feedback__updated_at")
        )
        shown: dict[str, None] = {}  # 마지막으로 보여 준 순서
        opinions: dict[str, tuple[datetime, bool]] = {}
        for content, is_helpful, saved_at in rows:
            shown.pop(content, None)
            shown[content] = None
            if saved_at is not None and (content not in opinions or saved_at >= opinions[content][0]):
                opinions[content] = (saved_at, bool(is_helpful))
        return [content for content in shown if content in opinions and not opinions[content][1]]

    @staticmethod
    async def find(recommendation_id: int) -> RecommendationFeedback | None:
        return await RecommendationFeedback.filter(recommendation_id=recommendation_id).first()

    @staticmethod
    async def upsert(
        recommendation_id: int, user_id: int, is_helpful: bool, reason: FeedbackReason | None
    ) -> RecommendationFeedback:
        """추천당 1행. 있으면 덮어씀 (도움 돼요면 reason은 None으로 지움, api.md 11-9)"""
        defaults = {"user_id": user_id, "is_helpful": is_helpful, "reason": reason}
        try:
            row, _ = await RecommendationFeedback.update_or_create(
                defaults=defaults, recommendation_id=recommendation_id
            )
        except IntegrityError:
            # 같은 추천에 두 번 연달아 눌러 동시에 만들려 한 경우: 먼저 만든 행을 덮어씀
            row, _ = await RecommendationFeedback.update_or_create(
                defaults=defaults, recommendation_id=recommendation_id
            )
        return row
