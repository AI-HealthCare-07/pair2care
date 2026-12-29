"""13장 챗봇 API: 질문은 큐에 넣고(202), 답은 워커가 만든 걸 조회. 지난 대화는 DB에서 읽음."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from fastapi.responses import ORJSONResponse

from app.dependencies.security import get_request_user
from app.dtos.chat import ChatQuestionRequest
from app.models.usage_counts import UsageStep
from app.models.users import User
from app.services.chat import ChatService
from app.services.usage import UsageService

chat_router = APIRouter(prefix="/chat", tags=["chat"])


@chat_router.post("/questions")
async def post_question(
    data: ChatQuestionRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
    background_tasks: BackgroundTasks,
) -> ORJSONResponse:
    code, body = await service.ask(user.id, data)  # 202 큐 등록, 200 위기 안내
    background_tasks.add_task(UsageService().record, user.id, UsageStep.CHAT_ASKED)  # 횟수만 (2-10)
    return ORJSONResponse(body, status_code=code)


@chat_router.get("/answers/{task_id}")
async def get_answer(
    task_id: str,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> dict:
    return await service.get_answer(user.id, task_id)


@chat_router.get("/messages")
async def list_messages(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[int | None, Query(ge=1)] = None,
) -> dict:
    return await service.list_messages(user.id, limit, cursor)


@chat_router.delete("/messages", status_code=status.HTTP_204_NO_CONTENT)
async def clear_messages(
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> None:
    await service.clear_messages(user.id)
