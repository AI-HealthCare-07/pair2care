"""14장 백오피스 관리자 지정, 변경, 회수와 이력 (api.md 14-11, 14-12). 총괄만.

역할과 이력은 한 트랜잭션에서 같이 바뀜. 총괄(SUPER_ADMIN)은 여기서 주거나 뺄 수 없고 운영 DB에서만 바꿈 (operations.md 2장).
"""

from datetime import datetime
from typing import Any, Final

from fastapi import HTTPException, status
from fastapi.concurrency import run_in_threadpool
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from app.core import default_logger
from app.core.exceptions import AppError, ErrorCode
from app.core.utils.security import verify_password
from app.dependencies.security import ADMIN_FORBIDDEN_DETAIL
from app.dtos.admin import RoleChangeRequest, RoleEventQuery
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.admin_role_events import AdminRoleEvent
from app.models.users import AdminRole, User
from app.services.admin_members import BAD_CURSOR_DETAIL, MEMBER_NOT_FOUND_DETAIL
from app.services.auth import LOGIN_FAIL_LIMIT, LOGIN_LOCK_SECONDS
from app.services.events import redis_client
from app.services.health_log_rules import KST, kst_day_range
from app.services.meal_feedback_rules import as_kst

PAGE_SIZE: Final = 20
REAUTH_KEY_PREFIX: Final = "admin_reauth_fail:"
REAUTH_FAILED_DETAIL: Final = "비밀번호를 다시 확인해 주세요."
REAUTH_LOCKED_DETAIL: Final = "비밀번호를 5번 틀려서 10분 뒤에 다시 시도할 수 있어요."
PROTECTED_DETAIL: Final = "총괄 권한은 이 화면에서 바꿀 수 없어요."
PENDING_DETAIL: Final = "삭제 요청이 있어요. 관리자 권한을 새로 지정하거나 변경할 수 없어요."
CONFLICT_DETAIL: Final = "다른 작업으로 권한이 바뀌었어요. 지금 권한을 다시 확인해 주세요."


class AdminRoleService:
    async def change_role(self, member_id: int, data: RoleChangeRequest, actor: User) -> dict[str, Any]:
        """14-11 지정, 변경, 회수. 하나라도 어긋나면 역할도 이력도 바뀌지 않음."""
        check_target(await User.get_or_none(id=member_id))  # 안 되는 대상이면 비밀번호를 세기 전에 끝냄
        await verify_actor(actor, data.current_password.get_secret_value())
        async with in_transaction() as conn:
            # 대상 → 처리자 순으로 잠금. 계정 삭제 처리(14-6)도 대상을 잠근 뒤 처리자 번호를 적어서 서로 물리지 않음
            target = check_target(
                await User.filter(id=member_id).using_db(conn).select_for_update().get_or_none()  # 잠근 뒤의 최신 값
            )
            boss = await User.filter(id=actor.id).using_db(conn).select_for_update().get()
            if not boss.is_active or boss.admin_role != AdminRole.SUPER_ADMIN:
                raise HTTPException(status.HTTP_403_FORBIDDEN, ADMIN_FORBIDDEN_DETAIL)
            if boss.hashed_password != actor.hashed_password:  # 확인하는 사이 비밀번호가 바뀜
                raise AppError(status.HTTP_403_FORBIDDEN, REAUTH_FAILED_DETAIL, ErrorCode.REAUTH_FAILED)
            if (target.admin_role, target.role_version) != (data.expected_role, data.expected_version) or (
                target.admin_role == data.new_role
            ):
                raise AppError(status.HTTP_409_CONFLICT, CONFLICT_DETAIL, ErrorCode.ROLE_CONFLICT)
            # 삭제 접수(2-9)도 users 행을 먼저 잠가서, 여기서 없으면 이 트랜잭션이 끝날 때까지 새로 생기지 않음
            if data.new_role and await AccountDeletionRequest.filter(user_id=target.id).using_db(conn).exists():
                raise AppError(status.HTTP_409_CONFLICT, PENDING_DETAIL, ErrorCode.DELETION_PENDING)
            now = datetime.now(KST)
            version = target.role_version + 1
            await (
                User.filter(id=target.id)
                .using_db(conn)
                .update(admin_role=data.new_role, role_version=version, updated_at=now)
            )
            event = await AdminRoleEvent.create(
                using_db=conn,
                actor_id=actor.id,
                target_id=target.id,
                old_role=target.admin_role,
                new_role=data.new_role,
                reason_code=data.reason_code,
                resulting_version=version,
                changed_at=now,
            )
        default_logger.info(
            "관리자 역할 변경 : target_id=%s actor_id=%s %s -> %s",
            target.id,
            actor.id,
            target.admin_role,
            data.new_role,
        )
        return {
            "target_id": target.id,
            "admin_role": data.new_role,
            "role_version": version,
            "changed_at": now.isoformat(),
            "event_id": event.id,
        }

    async def list_events(self, query: RoleEventQuery) -> dict[str, Any]:
        """14-12 최근 변경순 PAGE_SIZE개. 커서는 마지막 이력 번호."""
        rows = AdminRoleEvent.all()
        if query.target_id is not None:
            rows = rows.filter(target_id=query.target_id)
        if query.actor_id is not None:
            rows = rows.filter(actor_id=query.actor_id)
        if query.changed_from is not None:
            rows = rows.filter(changed_at__gte=kst_day_range(query.changed_from)[0])
        if query.changed_to is not None:
            rows = rows.filter(changed_at__lt=kst_day_range(query.changed_to)[1])
        if query.cursor is not None:
            last = await AdminRoleEvent.get_or_none(id=query.cursor)
            if last is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, BAD_CURSOR_DETAIL)
            rows = rows.filter(Q(changed_at__lt=last.changed_at) | Q(changed_at=last.changed_at, id__lt=last.id))
        events = await rows.order_by("-changed_at", "-id").limit(PAGE_SIZE + 1)
        page = events[:PAGE_SIZE]
        return {
            "items": [event_item(event) for event in page],
            "next_cursor": page[-1].id if len(events) > PAGE_SIZE else None,
        }


def check_target(target: User | None) -> User:
    if target is None or not target.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, MEMBER_NOT_FOUND_DETAIL)
    if target.admin_role == AdminRole.SUPER_ADMIN:  # 총괄 본인도 여기서 걸림
        raise AppError(status.HTTP_409_CONFLICT, PROTECTED_DETAIL, ErrorCode.PROTECTED_ROLE)
    return target


async def verify_actor(actor: User, password: str) -> None:
    """총괄 본인 비밀번호 확인. 로그인(2-2)과 같이 5번 틀리면 10분 잠금, 횟수는 로그인과 따로 셈."""
    key = f"{REAUTH_KEY_PREFIX}{actor.id}"
    async with redis_client() as redis:
        # 잠겼으면 세지 않음 : 다시 누를 때마다 10분이 새로 시작되지 않게
        if int(await redis.get(key) or 0) >= LOGIN_FAIL_LIMIT:
            raise reauth_locked(await redis.ttl(key))
        # 비교하기 전에 먼저 셈 : 여러 요청을 동시에 보내도 5번을 넘겨 맞혀 볼 수 없게
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, LOGIN_LOCK_SECONDS)
            tries, _ = await pipe.execute()
        # bcrypt는 느린 동기 계산이라 별도 스레드에서 (로그인과 같은 이유)
        is_right = tries <= LOGIN_FAIL_LIMIT and await run_in_threadpool(
            verify_password, password, actor.hashed_password
        )
        if not is_right:
            if tries >= LOGIN_FAIL_LIMIT:
                raise reauth_locked(LOGIN_LOCK_SECONDS)
            raise AppError(status.HTTP_403_FORBIDDEN, REAUTH_FAILED_DETAIL, ErrorCode.REAUTH_FAILED)
        await redis.delete(key)


def reauth_locked(seconds: int) -> AppError:
    return AppError(
        status.HTTP_429_TOO_MANY_REQUESTS,
        REAUTH_LOCKED_DETAIL,
        ErrorCode.REAUTH_LOCKED,
        extra={"retry_after": max(seconds, 1)},
    )


def event_item(event: AdminRoleEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "actor_id": event.actor_id,
        "target_id": event.target_id,
        "old_role": event.old_role,
        "new_role": event.new_role,
        "reason_code": event.reason_code,
        "changed_at": as_kst(event.changed_at).isoformat(),
    }
