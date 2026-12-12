"""13장 챗봇 API: 질문은 큐에 넣고(202), 답은 워커가 만든 걸 조회."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import ORJSONResponse

from app.dependencies.security import get_request_user
from app.dtos.chat import ChatQuestionRequest
from app.models.users import User
from app.services.chat import ChatService

chat_router = APIRouter(prefix="/chat", tags=["chat"])


@chat_router.post("/questions")
async def post_question(
    data: ChatQuestionRequest,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> ORJSONResponse:
    code, body = await service.ask(user.id, data)  # 202 큐 등록, 200 위기 안내
    return ORJSONResponse(body, status_code=code)


@chat_router.get("/answers/{task_id}")
async def get_answer(
    task_id: str,
    user: Annotated[User, Depends(get_request_user)],
    service: Annotated[ChatService, Depends(ChatService)],
) -> dict:
    return await service.get_answer(user.id, task_id)
