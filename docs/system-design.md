# System design guide

> Soft rules for code style, type hints and design. Goal: anyone (human or agent) writing the same feature ends up with the same shape of code.  
> Written in English like `AGENTS.md`. Answers, comments and docs are still in Korean.  
> Rules here describe what the code already does on `develop` (12/2). When the code and this doc disagree, follow this doc and fix the code in a separate PR.

## 1. Layers (backend)

| Layer | Folder | Shape | Does | Never |
|---|---|---|---|---|
| Router | `app/apis/v1/*_routers.py` | functions | parse request, `Depends(...)` the user and service, return DTO | business logic, ORM calls |
| Service | `app/services/<domain>.py` | `class <Domain>Service` | one use case per method, transactions, raise HTTP errors | raw SQL, formatting for one screen |
| Rules | `app/services/<domain>_rules.py` | module functions | pure calculations and checks (no DB, no I/O) | DB access, `await` |
| Repository | `app/repositories/<domain>_repository.py` | `class <Domain>Repository` | Tortoise queries for one table/aggregate | HTTP errors, business rules |
| Model | `app/models/` | Tortoise models | columns from `docs/erd.md` | columns not in the ERD |
| DTO | `app/dtos/` | pydantic models | request/response shapes from `docs/api.md` | logic |

- Inject services into routers with `Annotated[XService, Depends(XService)]`.
- Put pure logic in a `*_rules.py` module so it can be unit-tested without the DB.
- `shared/` (`TaskMessage`, `TaskResult`) is the only contract between `app` and `ai_worker`. It imports pydantic only.

## 2. Errors
- Default: `raise HTTPException(status_code=status.HTTP_4xx_..., detail=<Korean message>)`.
- Keep messages as `Final` constants at the top of the service (`NOT_FOUND_DETAIL: Final = "..."`).
- Use `AppError` with an `ErrorCode` (`app/core/exceptions.py`) only when the frontend must branch on the kind of error. Add the code to `docs/api.md` section 1 too.
- Re-raise with `from exc` (or `from None` to hide internals). Never swallow an exception silently.

## 3. Logging
- Backend: `from app.core import default_logger as logger`. Worker: `from ai_worker.core import default_logger as logger`.
- Never `print()`. Never create a new handler or call `logging.basicConfig`.
- Levels: `info` for job start/finish, `warning` for retried or recovered failures, `exception` inside `except` when the job fails.
- Log IDs (`user_id`, `meal_id`, `task_id`), never names, contacts, measurements or free-text health input.

## 4. Type hints
- Every function signature has parameter and return types, including `-> None`.
- Use built-in generics and unions: `list[int]`, `dict[str, Any]`, `str | None` (not `List`, `Optional`).
- New generics use `def first[T](items: list[T]) -> T` and new aliases use `type UserId = int` (Python 3.12+ syntax). Import `Protocol`, `Literal`, `TypedDict`, `TYPE_CHECKING`, `cast` from `typing` only when built-in syntax cannot do it.
- Module constants use `Final`. String choices use `StrEnum` (or the model's enum), not bare strings.
- Return DTOs or models, not loose `dict`, from services that feed an API response.
- `scripts/ci/check_mypy.sh` runs mypy; keep new code clean even though CI does not block on it yet.

## 5. Naming and comments
- Naming follows `AGENTS.md` section 4 (`snake_case`, `is_`/`has_`, role-revealing names).
- A module starts with a one-line Korean docstring that names its spec section, e.g. `"""6장 건강 기록 서비스 (api.md 6-1~6-5)."""`.
- Comments are Korean and explain **why** (spec link, edge case, decision), not what the next line does.
- Point to the spec by number (`api.md 5-2`, `REQ-USER-001`, `S-12`) so the reason can be traced.

## 6. Async, DB and AI calls
- DB and network calls are `async`. Wrap multi-row writes in `in_transaction()`.
- External AI calls: Semaphore cap, at most 3 retries with exponential backoff, mocked in tests (`AGENTS.md` section 5).
- Anything that takes seconds goes through Redis Stream to `ai_worker`; the worker writes job status to the DB.

## 7. Frontend
- Feature folders under `frontend/src/<feature>/` (e.g. `home/`, `records/`); shared UI in `components/common/`.
- Put pure view logic in `<feature>View.ts` with a vitest test; components stay thin.
- Screen copy lives in `labels.ts` constants, not inline strings.
- API calls go through `frontend/src/api/`; mock data only behind `VITE_USE_MOCK=true`.

## 8. Tests
- Backend: `app/tests/`, `ai_worker/tests/`, run with pytest (needs MySQL + Redis). Rules modules get plain unit tests.
- Frontend: vitest next to the code (`*.test.ts`).
- A bug fix ships with a test that fails before the fix.
