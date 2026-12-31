"""운동 칼로리에 쓰는 체중 (api.md 6-0-1). 저장(6-1)·수정(6-3)·목록(6-2)·요약(7-3)이 같이 씀.

운동한 날(KST)이 끝나기 전의 값만: ① 체중 기록(WEIGHT) 중 가장 최근 → ② 없으면 설문 몸무게 중 가장 최근 → ③ 없으면 None.
그날 뒤의 체중으로 예전 칼로리가 바뀌지 않게 (12/28 현지). 기록 수와 상관없이 쿼리 2개 (체중 기록 1, 설문 1).
"""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from app.models.health_logs import HealthLog, HealthLogType
from app.repositories.health_log_repository import HealthLogRepository
from app.repositories.health_profile_repository import HealthProfileRepository
from app.services.health_log_rules import KST, kst_day_range, weight_as_of


async def weights_by_log_id(user_id: int, records: Sequence[HealthLog]) -> dict[int, Decimal | None]:
    """운동 기록 id → 그날까지의 체중. 운동 기록이 없으면 조회하지 않음."""
    day_ends = {
        record.id: kst_day_range(record.measured_at.astimezone(KST).date())[1]
        for record in records
        if record.log_type == HealthLogType.EXERCISE
    }
    if not day_ends:
        return {}
    last_end = max(day_ends.values())
    logged = await HealthLogRepository().list_weights_before(user_id, last_end)
    surveyed = await HealthProfileRepository().list_weights_before(user_id, last_end)
    logged_times, logged_kg = [at for at, _ in logged], [kg for _, kg in logged]
    surveyed_times, surveyed_kg = [at for at, _ in surveyed], [kg for _, kg in surveyed]
    by_day_end: dict[datetime, Decimal | None] = {}  # 같은 날 운동은 한 번만 찾음
    for end in set(day_ends.values()):
        weight = weight_as_of(logged_times, logged_kg, end)
        by_day_end[end] = weight if weight is not None else weight_as_of(surveyed_times, surveyed_kg, end)
    return {log_id: by_day_end[end] for log_id, end in day_ends.items()}
