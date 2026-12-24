"""14장 백오피스 API (api.md 14-0~14-15). 14-0 요약과 14-15 이용 현황은 세 역할 모두, 삭제 요청과 회원, 관리자 현황은 총괄만, 나머지는 총괄, 운영 관리자만 (일반 회원은 403)."""

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from app.dependencies.security import get_any_admin, get_operator, get_super_admin
from app.dtos.admin import (
    AccessLogQuery,
    FoodCandidateRequest,
    LabeledFilter,
    MailCheckRequest,
    MealLabelRequest,
    MemberListQuery,
    MemberSearchRequest,
    RoleChangeRequest,
    RoleEventQuery,
)
from app.dtos.usage import UsagePeriod
from app.models.users import AdminRole, User
from app.services.account_deletion import AccountDeletionService
from app.services.admin_access import AdminAccessService, finish_access
from app.services.admin_foods import AdminFoodService
from app.services.admin_managers import AdminManagerService
from app.services.admin_meals import AdminMealService
from app.services.admin_members import AdminMemberService
from app.services.admin_roles import AdminRoleService
from app.services.usage import UsageService


class AdminRoute(APIRoute):
    """관리자 API 공통.

    - 접속기록(14-13)에 결과 코드를 채움. 행은 권한 확인(require_admin_role)에서 먼저 넣음
    - 입력 검사 실패(422) 응답에서 보낸 값을 뺌. FastAPI 기본은 본문을 그대로 돌려줘서 14-11의 비밀번호가 섞임
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                response = await handler(request)
            except RequestValidationError as error:
                await finish_access(request, status.HTTP_422_UNPROCESSABLE_CONTENT)
                fields = ("type", "loc", "msg")
                raise RequestValidationError([{key: e[key] for key in fields} for e in error.errors()]) from None
            except Exception as error:  # HTTPException과 AppError는 status_code가 있고, 나머지는 서버 오류
                await finish_access(request, getattr(error, "status_code", status.HTTP_500_INTERNAL_SERVER_ERROR))
                raise
            await finish_access(request, response.status_code)
            return response

        return handle


admin_router = APIRouter(prefix="/admin", tags=["admin"], route_class=AdminRoute)


def no_store(response: Response) -> None:
    """회원 한 사람 한 사람이 보이는 응답은 브라우저가 저장하지 않게."""
    response.headers["Cache-Control"] = "no-store"


@admin_router.get("/summary")
async def get_summary(
    admin: Annotated[User, Depends(get_any_admin)],
    meals: Annotated[AdminMealService, Depends(AdminMealService)],
    foods: Annotated[AdminFoodService, Depends(AdminFoodService)],
    deletions: Annotated[AccountDeletionService, Depends(AccountDeletionService)],
    members: Annotated[AdminMemberService, Depends(AdminMemberService)],
    managers: Annotated[AdminManagerService, Depends(AdminManagerService)],
    usage: Annotated[UsageService, Depends(UsageService)],
) -> dict[str, Any]:
    """14-0 대시보드 숫자. 개수만이라 조회 관리자도 봄. 관리자 인원과 메일 확인 건수는 총괄에게만 줌."""
    summary: dict[str, Any] = {
        **await meals.summary(),
        **await foods.summary(),
        **await deletions.summary(),
        **await members.summary(),
        **await usage.summary(),
    }
    if admin.admin_role == AdminRole.SUPER_ADMIN:
        summary["mail_check_count"] = await deletions.mail_check_count()
        summary["manager_counts"] = await managers.role_counts()
    return summary


@admin_router.get("/usage")
async def get_usage(
    _admin: Annotated[User, Depends(get_any_admin)],
    service: Annotated[UsageService, Depends(UsageService)],
    days: Annotated[UsagePeriod, Query()],
) -> dict[str, Any]:
    """14-15 이용 현황 상세. 기간 전체와 날짜별 숫자. 합친 숫자만이라 조회 관리자도 봄."""
    return await service.detail(days)


@admin_router.get("/meals")
async def list_meals(
    _admin: Annotated[User, Depends(get_operator)],
    service: Annotated[AdminMealService, Depends(AdminMealService)],
    labeled: Annotated[LabeledFilter, Query()] = LabeledFilter.UNLABELED,
    before_id: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    """14-1 라벨링할 식단 사진 목록 (모델 개선 동의자만, 최신부터 30개)."""
    return await service.list_meals(labeled, before_id)


@admin_router.put("/meals/{meal_id}/label")
async def put_meal_label(
    meal_id: int,
    data: MealLabelRequest,
    admin: Annotated[User, Depends(get_operator)],
    service: Annotated[AdminMealService, Depends(AdminMealService)],
) -> dict[str, Any]:
    """14-2 정답 라벨 달기, 고치기."""
    return await service.put_label(meal_id, data, admin)


@admin_router.get("/food-candidates")
async def list_food_candidates(
    _admin: Annotated[User, Depends(get_operator)],
    service: Annotated[AdminFoodService, Depends(AdminFoodService)],
) -> dict[str, Any]:
    """14-3 18종 밖 라벨 이름마다 사진 수와 영양 정보."""
    return await service.list_candidates()


@admin_router.put("/food-candidates/{name}")
async def put_food_candidate(
    name: Annotated[str, Path(min_length=1, max_length=50)],
    data: FoodCandidateRequest,
    admin: Annotated[User, Depends(get_operator)],
    service: Annotated[AdminFoodService, Depends(AdminFoodService)],
) -> dict[str, Any]:
    """14-4 새 음식 후보의 식약처 식품코드와 1인분 영양값 넣기, 고치기."""
    return await service.put_candidate(name, data, admin)


@admin_router.get("/deletion-requests")
async def list_deletion_requests(
    _admin: Annotated[User, Depends(get_super_admin)],
    service: Annotated[AccountDeletionService, Depends(AccountDeletionService)],
) -> dict[str, Any]:
    """14-5 계정 삭제 요청 목록."""
    return await service.list_requests()


@admin_router.post("/deletion-requests/{request_id}/process")
async def process_deletion_request(
    request_id: int,
    admin: Annotated[User, Depends(get_super_admin)],
    service: Annotated[AccountDeletionService, Depends(AccountDeletionService)],
) -> dict[str, Any]:
    """14-6 계정과 건강 기록, 사진을 지우고 완료 메일을 보냄. 되돌릴 수 없음."""
    return await service.process(request_id, admin)


@admin_router.post("/deletion-requests/{request_id}/mail-check")
async def resolve_mail_check(
    request_id: int,
    body: MailCheckRequest,
    admin: Annotated[User, Depends(get_super_admin)],
    service: Annotated[AccountDeletionService, Depends(AccountDeletionService)],
) -> dict[str, Any]:
    """14-14 완료 메일이 갔는지 사람이 확인한 결과. 안 갔으면 다시 보냄."""
    return await service.resolve_mail_check(request_id, body.was_sent, admin)


@admin_router.get("/members", dependencies=[Depends(no_store)])
async def list_members(
    _admin: Annotated[User, Depends(get_super_admin)],
    query: Annotated[MemberListQuery, Query()],
    service: Annotated[AdminMemberService, Depends(AdminMemberService)],
) -> dict[str, Any]:
    """14-7 회원 목록 (최근 가입순 20개)."""
    return await service.list_members(query)


@admin_router.post("/members/search", dependencies=[Depends(no_store)])
async def search_members(
    _admin: Annotated[User, Depends(get_super_admin)],
    query: MemberSearchRequest,
    service: Annotated[AdminMemberService, Depends(AdminMemberService)],
) -> dict[str, Any]:
    """14-8 회원 검색. 읽기만 하지만 검색어가 주소와 접근 로그에 남지 않게 POST로 받음."""
    return await service.list_members(query)


@admin_router.get("/members/{member_id}", dependencies=[Depends(no_store)])
async def get_member(
    member_id: Annotated[int, Path(ge=1)],
    _admin: Annotated[User, Depends(get_super_admin)],
    service: Annotated[AdminMemberService, Depends(AdminMemberService)],
) -> dict[str, Any]:
    """14-9 회원 상세."""
    return await service.get_member(member_id)


@admin_router.get("/managers", dependencies=[Depends(no_store)])
async def list_managers(
    _admin: Annotated[User, Depends(get_super_admin)],
    service: Annotated[AdminManagerService, Depends(AdminManagerService)],
    role: Annotated[AdminRole | None, Query()] = None,
    cursor: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    """14-10 관리자 목록과 역할별 인원."""
    return await service.list_managers(role, cursor)


@admin_router.patch("/members/{member_id}/admin-role", dependencies=[Depends(no_store)])
async def change_admin_role(
    member_id: Annotated[int, Path(ge=1)],
    data: RoleChangeRequest,
    admin: Annotated[User, Depends(get_super_admin)],
    service: Annotated[AdminRoleService, Depends(AdminRoleService)],
) -> dict[str, Any]:
    """14-11 관리자 지정, 변경, 회수. 총괄 본인 비밀번호를 다시 받음."""
    return await service.change_role(member_id, data, admin)


@admin_router.get("/manager-role-events", dependencies=[Depends(no_store)])
async def list_role_events(
    _admin: Annotated[User, Depends(get_super_admin)],
    query: Annotated[RoleEventQuery, Query()],
    service: Annotated[AdminRoleService, Depends(AdminRoleService)],
) -> dict[str, Any]:
    """14-12 관리자 역할 변경 이력."""
    return await service.list_events(query)


@admin_router.get("/access-logs", dependencies=[Depends(no_store)])
async def list_access_logs(
    request: Request,
    _admin: Annotated[User, Depends(get_super_admin)],
    query: Annotated[AccessLogQuery, Query()],
    service: Annotated[AdminAccessService, Depends(AdminAccessService)],
) -> dict[str, Any]:
    """14-13 운영진 접속기록 (최신부터 20개). 이 목록을 본 것도 기록에 남음."""
    return await service.list_logs(query, getattr(request.state, "access_log_id", None))
