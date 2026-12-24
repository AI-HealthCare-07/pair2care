import asyncio
import socket
from datetime import date, datetime

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import ResponseError

from ai_worker.chatbot.llm import preload_sdk
from ai_worker.core import config
from ai_worker.core import default_logger as logger
from ai_worker.llm_mock import startup_line

# meal_runner가 app 설정(app.core.config)을 불러옴 → 워커 시작 때 Config 검사가 돌아,
# 설정이 틀리면(운영인데 MEAL_STORAGE=local, R2 값 빔, 짧은 SECRET_KEY) Redis 작업을 받기 전에 끝남
# (#326 CodeRabbit 지적 2). 함수 안으로 옮기면 이 검사가 사라짐 → ai_worker/tests/test_worker_startup_config.py
from ai_worker.tasks.meal_runner import meal_status, run_meal_classify
from shared.tasks import DEAD_LETTER_KEY, GROUP_NAME, KST, RESULT_CHANNEL, STREAM_KEY, TaskMessage, TaskResult, TaskType

CONSUMER_NAME = config.WORKER_NAME or socket.gethostname()
# ↑ Consumer 이름이 워커마다 달라야 "내 Pending"이 안 섞임 (같은 이름이면 두 워커가 서로의 메시지를 재처리)
#   Docker는 컨테이너를 새로 만들면 호스트명이 바뀜 → 옛 이름의 Pending은 claim_stuck이 5분 뒤 가져감
DEAD_LETTER_MAXLEN = 1000  # dead-letter가 끝없이 쌓이지 않게 대략 최근 1000건만 남김

# ── 4단계: 워커가 처리 도중 죽었을 때 남은 메시지 되살리기 ──
# 처리 중 워커가 꺼지면 XACK을 못 한 메시지가 Pending 목록(PEL)에 계속 남음.
# ">"로 읽으면 "아무도 안 가져간 새 메시지"만 오기 때문에 그 메시지는 다시 안 옴 → 아래 두 가지로 되살림
#   A. 시작할 때 내 Pending 다시 처리 (recover_own_pending)
#   B. 다른 워커가 죽어서 오래 멈춘 메시지를 뺏어 와 처리 (claim_stuck, XAUTOCLAIM)
CLAIM_IDLE_MS = 300_000  # 5분 넘게 ACK 안 된 메시지만 뺏어 옴 (밀리초)
# ↑ 정상 처리 중인 메시지를 뺏으면 같은 작업을 두 워커가 동시에 하게 됨
#   한 작업 최대 시간(처리 3번 + 재시도 대기 1초·2초, LLM은 수십 초 걸릴 수 있음)보다 넉넉해야 함
CLAIM_EVERY_SEC = 30  # 30초마다 한 번씩 멈춘 메시지 확인
MAX_DELIVERIES = 3  # 3번보다 많이 배달됐으면 독이 든 메시지(받을 때마다 워커를 죽이는 메시지)로 봄
# ↑ run_with_retry의 3번과는 다른 숫자: 이건 "워커가 죽어서 다시 배달된 횟수"


async def ensure_group(redis: Redis) -> None:
    """Consumer Group이 없으면 만든다. 이미 있으면 그냥 넘어감."""
    try:
        await redis.xgroup_create(STREAM_KEY, GROUP_NAME, id="0", mkstream=True)
        # id="0" : 워커가 꺼져 있던 동안 쌓인 메시지도 모두 읽어옴
        # mkstream=True : FastAPI보다 워커가 먼저 실행되어도 스트림을 자동 생성
    except ResponseError as e:
        if "BUSYGROUP" not in str(e):  # 그룹이 이미 있을 때 Redis가 주는 에러 이름
            raise


async def handle(task: TaskMessage) -> None:
    """작업 종류별 처리. 식단은 분류 runner, LLM은 추천 runner, 챗봇은 챗봇 runner, 결과지 인식은 OCR runner에 연결됨."""
    if task.task_type == TaskType.MEAL_CLASSIFY:
        await run_meal_classify(task)
    elif task.task_type == TaskType.RECOMMEND_LLM:
        from ai_worker.tasks.recommendation_runner import run_recommendation

        await run_recommendation(task)
    elif task.task_type == TaskType.CHATBOT_ANSWER:
        from ai_worker.tasks.chatbot_runner import run_chatbot

        await run_chatbot(task)
    elif task.task_type == TaskType.CHECKUP_OCR:
        from ai_worker.tasks.ocr_runner import run_checkup_ocr

        await run_checkup_ocr(task)
    else:
        logger.warning("처리 함수가 없는 작업 종류: %s (task_id=%s)", task.task_type, task.task_id)


MAX_ATTEMPTS = 3


async def run_with_retry(task: TaskMessage) -> bool:
    """성공하면 True, 3번 다 실패하면 False"""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            await handle(task)
            return True
        except Exception:
            if task.task_type in (TaskType.RECOMMEND_LLM, TaskType.CHATBOT_ANSWER, TaskType.CHECKUP_OCR):
                logger.error("LLM 작업 실패 (%s/%s): task_id=%s", attempt, MAX_ATTEMPTS, task.task_id)
            else:
                logger.exception("작업 실패 (%s/%s): %s", attempt, MAX_ATTEMPTS, task.task_id)
            if attempt < MAX_ATTEMPTS:
                # attempt=1 -> 2**0 = 1초 대기, attempt=2 -> 2**1 = 2초 대기
                await asyncio.sleep(2 ** (attempt - 1))
    return False


async def process_message(redis: Redis, message_id: str, fields: dict[str, str]) -> None:
    # A. 깨진 메시지 → 재시도 없이 dead-letter
    try:
        task = TaskMessage.model_validate_json(fields["payload"])
    except (KeyError, ValidationError):  # KeyError: fields에 "payload"가 아예 없을 때
        # payload 내용은 로그에 안 찍음: 건강 정보가 들어갈 수 있어서 (REQ-NFR-006)
        logger.error("깨진 메시지: %s", message_id)
        await redis.xadd(
            DEAD_LETTER_KEY,
            {"message_id": message_id, "reason": "INVALID_MESSAGE"},
            maxlen=DEAD_LETTER_MAXLEN,
            approximate=True,
        )
        await redis.xack(STREAM_KEY, GROUP_NAME, message_id)
        return

    logger.info("작업 받음: %s %s", task.task_type, task.task_id)

    # B. 처리 (최대 3번)
    is_success = await run_with_retry(task)
    if not is_success:
        await redis.xadd(
            DEAD_LETTER_KEY,
            {"message_id": message_id, "reason": "MAX_RETRY_EXCEEDED", "payload": fields["payload"]},
            maxlen=DEAD_LETTER_MAXLEN,
            approximate=True,
        )
    await finish_message(redis, message_id, task, is_success)


async def finish_message(redis: Redis, message_id: str, task: TaskMessage, is_success: bool) -> None:
    # 발행할 상태는 DB가 정함: 3번 다 실패면 여기서 FAILED로 바꾸고, 식단의 재시도 없는 실패(없는 라벨 등)는
    # runner가 이미 FAILED로 저장하고 정상으로 끝남
    status: str | None
    if task.task_type == TaskType.RECOMMEND_LLM:
        from ai_worker.tasks.recommendation_runner import recommendation_status

        status = await recommendation_status(task, mark_failed=not is_success)
    elif task.task_type == TaskType.CHATBOT_ANSWER:
        from ai_worker.tasks.chatbot_runner import chatbot_status

        status = await chatbot_status(task, mark_failed=not is_success)
    elif task.task_type == TaskType.CHECKUP_OCR:
        from ai_worker.tasks.ocr_runner import ocr_status

        status = await ocr_status(task, mark_failed=not is_success)
    else:
        status = await meal_status(task, mark_failed=not is_success)
    if status not in ("COMPLETED", "FAILED"):
        await redis.xack(STREAM_KEY, GROUP_NAME, message_id)
        return
    # 결과 양식은 shared/tasks.py의 TaskResult 하나 (작업 필드 + status). model_validate로 status 값도 검사
    result = TaskResult.model_validate({**task.model_dump(), "status": status})
    await redis.publish(RESULT_CHANNEL, result.model_dump_json())
    # 발행한 뒤에 ACK: 발행 전에 워커가 죽으면 다시 처리해서 알림을 잃지 않음 (api.md 10-2)
    await redis.xack(STREAM_KEY, GROUP_NAME, message_id)


async def handle_claimed(redis: Redis, message_id: str, fields: dict[str, str]) -> None:
    """다시 가져온 메시지: 너무 많이 배달됐으면 dead-letter, 아니면 평소처럼 처리."""
    # 스트림에서 지워지거나 잘린(MAXLEN) 메시지는 Pending에 id만 남아 fields가 None·{}로 옴
    # → 처리할 내용이 없으니 ACK만 하고 끝냄 (None이면 fields["payload"]가 TypeError라 워커가 죽음)
    if not fields:
        logger.warning("내용이 사라진 메시지, ACK만 함: %s", message_id)
        await redis.xack(STREAM_KEY, GROUP_NAME, message_id)
        return

    # XPENDING으로 이 메시지가 지금까지 몇 번 배달됐는지 확인
    # (">"·"0"으로 읽거나 XAUTOCLAIM으로 가져올 때마다 Redis가 1씩 올림 → 지금 배달도 포함된 숫자)
    info = await redis.xpending_range(STREAM_KEY, GROUP_NAME, min=message_id, max=message_id, count=1)
    times = info[0]["times_delivered"] if info else 1

    if times > MAX_DELIVERIES:
        # 받을 때마다 워커가 죽는 메시지 → 또 처리하면 또 죽으니까 처리하지 않고 치움
        logger.error("배달 %s번 넘음, dead-letter로: %s", times, message_id)
        await redis.xadd(
            DEAD_LETTER_KEY,
            {"message_id": message_id, "reason": "MAX_DELIVERIES_EXCEEDED", "payload": fields.get("payload", "")},
            maxlen=DEAD_LETTER_MAXLEN,
            approximate=True,
        )
        try:
            task = TaskMessage.model_validate_json(fields.get("payload", ""))
        except ValidationError:
            await redis.xack(STREAM_KEY, GROUP_NAME, message_id)
        else:
            await finish_message(redis, message_id, task, False)
        return

    await process_message(redis, message_id, fields)


async def claim_stuck(redis: Redis) -> None:
    """B. 다른 워커가 죽어서 CLAIM_IDLE_MS 넘게 멈춘 메시지를 내 것으로 가져와 처리."""
    # XAUTOCLAIM = "CLAIM_IDLE_MS 넘게 ACK 안 된 Pending 메시지를 찾아서 주인을 나로 바꿔 줘"
    # 돌려주는 값 3개: 다음에 이어서 찾을 위치, 가져온 메시지들, 그사이 스트림에서 지워진 id들 (Redis 7+)
    # 한 번에 10개만 가져오고 다음 위치는 버림 → 30초 뒤 처음(0-0)부터 다시 찾으니까 결국 다 처리됨
    _next_id, messages, _deleted = await redis.xautoclaim(
        STREAM_KEY,
        GROUP_NAME,
        CONSUMER_NAME,
        min_idle_time=CLAIM_IDLE_MS,
        start_id="0-0",
        count=10,
    )
    for message_id, fields in messages:
        logger.warning("멈춘 메시지 가져옴: %s", message_id)
        await handle_claimed(redis, message_id, fields)


async def recover_own_pending(redis: Redis) -> None:
    """A. 워커가 죽기 전에 가져갔지만 ACK 못 한 내 메시지를 다시 처리."""
    while True:
        # ">" 대신 "0" = "새 메시지 말고, 내가(CONSUMER_NAME) 가져갔는데 아직 ACK 안 한 메시지를 처음부터 줘"
        # block을 안 줘서 없으면 바로 빈 결과가 옴
        streams = await redis.xreadgroup(GROUP_NAME, CONSUMER_NAME, {STREAM_KEY: "0"}, count=10)
        if not streams or not streams[0][1]:
            break  # 내 Pending이 비었으면 끝
        # 처리한 메시지는 XACK돼서 Pending에서 빠짐 → 다음 바퀴엔 남은 것만 옴
        for message_id, fields in streams[0][1]:
            await handle_claimed(redis, message_id, fields)


async def purge_old_rows(now: datetime) -> None:
    """보관 기간이 지난 행 지우기. 하나가 실패해도 나머지는 지움."""
    from ai_worker.tasks.chatbot_runner import purge_old_messages
    from app.services.usage import purge_old_usage

    for name, purge in (
        ("30일 지난 대화", purge_old_messages),
        ("90일 지난 이용 기록", purge_old_usage),  # DB 연결은 앞의 purge_old_messages가 열어 둠
    ):
        try:
            logger.info("%s 지움: %d행", name, await purge(now))
        except Exception:
            logger.exception("%s 지우기 실패", name)


async def main() -> None:
    redis = Redis(host=config.REDIS_HOST, port=config.REDIS_PORT, decode_responses=True)
    await ensure_group(redis)
    logger.info("워커 시작: %s", CONSUMER_NAME)
    if mock_line := startup_line():  # 로컬 부하 테스트 전용 LLM 모킹 (운영 ENV=prod면 꺼짐)
        logger.warning(mock_line)
    try:
        preload_sdk()  # 작업을 받기 전에 (첫 챗봇 질문이 느려지지 않게)
    except Exception:  # 못 불러와도 식단 분류 같은 다른 작업은 계속 처리
        logger.exception("anthropic SDK 미리 불러오기 실패")
    await recover_own_pending(redis)  # A. 시작할 때 한 번: 죽기 전에 못 끝낸 내 메시지부터

    loop = asyncio.get_running_loop()
    last_claim = loop.time()  # 마지막으로 멈춘 메시지를 확인한 시각 (초)
    from ai_worker.tasks.chatbot_runner import purge_due
    from ai_worker.tasks.drop_runner import run_if_new_slot as run_drops_if_new_slot
    from ai_worker.tasks.reminder_runner import run_if_new_slot

    last_purged_on: date | None = None  # 30일 지난 대화를 마지막으로 지운 날 (KST)
    last_reminder_slot: datetime | None = None  # 마지막으로 리마인더를 확인한 10분 슬롯
    last_drop_slot: datetime | None = None  # 마지막으로 물방울을 정산한 10분 슬롯 (None이라 켜지자마자 한 번)
    while True:
        # C. 하루 1번 30일 지난 챗봇 대화(api.md 13-3)와 90일 지난 이용 기록(2-10) 지우기. 실패해도 작업 처리는 계속, 다음 날 다시
        now = datetime.now(KST)
        if purge_due(now, last_purged_on):
            last_purged_on = now.date()
            await purge_old_rows(now)
        # D. 10분 슬롯이 바뀌면 정한 시각 챌린지 리마인더 (api.md 12-3, 정할 것 28번). 실패해도 작업 처리는 계속
        last_reminder_slot = await run_if_new_slot(redis, now, last_reminder_slot)
        # E. 10분 슬롯이 바뀌면 물방울 정산 (api.md 8-16 : 빠진 가입 보상 → 챌린지 보상). 실패해도 작업 처리는 계속
        last_drop_slot = await run_drops_if_new_slot(now, last_drop_slot)
        # B. 30초마다 다른 워커가 놓친 메시지 확인
        # 아래 xreadgroup이 block=5000이라 메시지가 없어도 5초마다 여기로 돌아옴 → 확인이 밀리지 않음
        if loop.time() - last_claim >= CLAIM_EVERY_SEC:
            await claim_stuck(redis)
            last_claim = loop.time()

        # ">"  : "아직 아무도 안 가져간 새 메시지만" 이라는 뜻
        streams = await redis.xreadgroup(
            GROUP_NAME,
            CONSUMER_NAME,
            {STREAM_KEY: ">"},
            count=1,
            block=5000,  # 메시지가 없으면 5초 기다림
        )
        if not streams:
            continue

        for _stream, messages in streams:
            for message_id, fields in messages:
                await process_message(redis, message_id, fields)


if __name__ == "__main__":
    asyncio.run(main())
