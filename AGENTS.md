# AGENTS.md

> The rule file every coding agent (Claude Code, Codex, Cursor, ...) reads before any work. `CLAUDE.md` only imports this file, so edit rules here.  
> Keep it short. When an agent makes a mistake, add one line. When a decision changes, update this file in the same PR.  
> Code style, type hints and design principles live in `docs/system-design.md`.

## 0. Output language
- **Always answer, write commit messages, PR text, code comments and docs in Korean.** Identifiers stay in English.
- This file is written in English only so that every agent parses it the same way.

## 1. Project overview
- Name: service **Pair n Care** (screens, manifest, slides) / team **Pair 2 Care** (OZ team 2; repo, DB and Docker names stay `pair2care`)
- Service: chronic-disease lifestyle challenge web service. Required: prediction model, tracking dashboard, lifestyle challenge. Optional (all implemented): LLM prevention advice, meal image classification and nutrition, notifications (source `docs/topic_talos.md`)
- Goal: help people in their 30s–60s whose blood pressure / glucose is normal-to-borderline keep up lifestyle changes through a risk reference value, a buddy challenge and logging (draft; align with the problem statement in `docs/00_프로젝트_정리.md` once final)
- Period: 2026-11-16 ~ 2026-12-30 demo day, results due 12-29
- Team roles: `docs/team.md`

## 2. Tech stack
- Backend: Python 3.13, FastAPI, Tortoise ORM + aerich (migrations), JWT auth, based on the official template `OZ-Coding-School/AI_HealthCare_Final_Project_Template`
- Packages: uv (`uv sync --all-groups --frozen`), dependency groups `app` / `ai` / `dev` / `ml`. Put a new package in the right group and commit `uv.lock` with it
- Frontend: React 19 + Vite + TypeScript, react-router, vitest, vite-plugin-pwa (injectManifest). Lives in `frontend/`; mock mode is `VITE_USE_MOCK=true`
- DB: MySQL 8.0 (utf8mb4), Redis
- AI
  - Risk prediction: logistic regression (chosen over XGBoost on 11/24). FastAPI infers straight from the coefficient JSON (`app/services/prediction/model_files/`)
  - Prevention advice: Claude API, Haiku 5.5 in both dev and prod (`CLAUDE_MODEL`, switched 12/2, evidence `ai_worker/evaluation/bench/`). The model only picks IDs from official-guideline candidates (`docs/llm-pipeline.md`)
  - Meal image classification: frozen DINOv3 ViT-S/16 backbone + linear head (27 Korean dishes, `food-cls-v3`), no vision-LLM fallback
  - Meal chatbot grounding: compare RAG (OpenAI `text-embedding-3-small`) vs CAG, then decide
- Deploy: AWS EC2 + Docker Compose (nginx / fastapi / redis / ai-worker / DB containers, multi-stage builds), `scripts/deployment.sh`. Meal model files live in the server volume `ml_models/`; the versioned original is in the private Hugging Face repo `pair2care/meal-food-cls` (`ml/meal_hub.py`), which the service does not read
- Architecture: Client → Nginx (HTTPS, reverse proxy) → FastAPI (producer) → Redis Stream (XADD) → AI Worker (consumer group, XACK) → Redis Pub/Sub → FastAPI → SSE to the client
  - Only jobs that take seconds (LLM advice, image classification) go to the worker. Light predictions (ms) run inside FastAPI
  - State: **the worker writes job status to the DB itself** (`meals` / `recommendations`: PENDING → PROCESSING → COMPLETED / FAILED). Pub/Sub only says "done". The DB is the source of truth
  - Worker failure: reprocess own pending on start, XAUTOCLAIM jobs idle over 5 min, dead-letter (`ai:tasks:dead`) after 3 deliveries
  - Job message format is fixed in one file, `shared/tasks.py` (`TaskMessage`, `TaskResult`). `shared/` uses pydantic only and never imports `app` or `ai_worker`. Put it in the stream as a single `payload` field
  - `shared/atomic_file.py` (standard library only) is the one atomic file write (temp file, mode, stale-copy cleanup) used by both `ml/` and `scripts/`. `ml/` does not import `scripts/`

## 3. Directory layout
```
app/                # FastAPI
├── apis/v1/        # routers only, no business logic
├── services/       # business logic
├── repositories/   # DB reads/writes (services use these, not the ORM directly)
├── models/         # Tortoise models
├── dtos/           # request/response schemas
├── core/           # config, db, jwt, logger
└── tests/
ai_worker/          # Redis Stream consumer (tasks/, schemas/)
ml/                 # prediction model training/validation + meal classifier training (raw data and photos stay outside the repo, ml/README.md)
infra/              # nginx config, deploy compose
envs/               # commit only example.*.env. Never commit .local.env / .prod.env
scripts/            # ci (ruff, mypy, tests), deploy, certbot
frontend/           # React + Vite
docs/               # planning docs + meeting notes (section 7)
```
- When a folder gets its own rules, add an `AGENTS.md` in that folder.

## 4. Code rules (details in `docs/system-design.md`)
- Functions/variables `snake_case`, classes `PascalCase`, constants `UPPER_SNAKE`
- Booleans start with `is_` / `has_` (e.g. `is_active`)
- Names say their role (`user_id`, not `id`)
- Type hints are required. One function does one thing
- Use the logger, never `print()`
- API response shape, endpoints and field names must match `docs/api.md`. A new API that is not in the spec: update the spec first
- DB tables and columns follow `docs/erd.md`. Never add a column on your own
- Imports stay at the top of the module in three groups: standard library, third-party, project (`app`, `ai_worker`, `shared`). Type-only imports that would cause a circular import go in a module-level `if TYPE_CHECKING:` block. Same for test files

## 5. AI feature rules
- Dev, tests and production all use Claude Haiku (12/2 benchmark: same required metrics as Sonnet, 2x faster, 29x cheaper, `ai_worker/evaluation/bench/README.md`). Rerun the same benchmark before switching models
- LLM / OCR / embedding calls are `async` with a Semaphore cap; retry with exponential backoff at most 3 times (no infinite retry). Tests use mocked responses
- Apply prompt caching to fixed system prompts and grounding docs; cache answers to identical questions
- Log params, data version and metrics of every training run to MLflow. Never deploy a model without a record
- Show predictions only as a "management index reference value" (screen names "혈당 관리 지수", "혈압 관리 지수"; never "위험도" in user-facing text since 12/14, MOHW non-medical health service guideline p.20). Take the name from `INDEX_NAME` / `INDEX_NAME_BY_DISEASE` in `frontend/src/prediction/labels.ts` and `app/services/prediction/display_text.py`. Never write "diagnosis" or "confirmed onset"
- LLM advice answers only within official guidelines (KDCA etc.). With no grounding, answer "don't know"
- Prediction and advice screens carry the "not a medical diagnosis, consult a professional" notice
- No target leakage in preprocessing (columns from the same time point or outcome as the target)
- Keep prompts in one place, `prompts/`, not scattered in code

## 6. Workflow
- **Plan first.** Before editing, write a short plan and ask the human questions instead of guessing. Get a sub-agent review of the plan, then implement, then review again
- Read the related `REQ-xxx`, the API spec and `docs/system-design.md` before building a feature. If a plan item conflicts with them, stop and explain the conflict and the decision needed
- The plan lives in the project-root `plan.md`: one checkbox per observable behavior (goal, files to touch, what not to do, done criteria). It is personal and **never committed** (`/plan.md` is in `.gitignore`, mentor decision 12/1). Do not mention it in code, tests, docs, commits or PRs

### When the human says `go` (TDD, one item at a time)
1. Take the first unchecked item in `plan.md`. If there is no `plan.md`, say a plan is needed first
2. Write one test for that behavior and confirm it fails for the intended reason
3. Make the smallest code change that passes it
4. Refactor only while tests pass; keep structural changes separate from behavior changes
5. Run the related tests and the fast suite (ruff, frontend vitest, related pytest), then check the item off
- When asked to commit, keep commits small and do not mix refactoring with behavior changes

## 7. Docs (`docs/`)
- `requirements.md` requirements, feature IDs `REQ-CATEGORY-001` (e.g. `REQ-USER-001`)
- `wireframe.md` wireframe links (Figma) and screen list
- `erd.md` ERD and table spec
- `survey-mapping.md` survey ↔ KNHANES code mapping. Prediction inputs are stored as raw KNHANES codes, including skipped-question codes
- `api.md` API spec, each API lists its `REQ-xxx`
- `system-design.md` style guide, type hints, design principles
- Daily scrum notes go to the team Notion page, not the repo

## 8. Git rules
- Branches: `main` (deploy, protected) ← `develop` (default) ← `feature/<name>`, urgent fixes `hotfix/<name>`
- Always start work from `develop` on a new `feature/` branch
- Commits: `feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:` prefix + Korean summary
- PRs go to `develop`, one feature per PR, merge after one approval
- Ship tests with new features
- **Hard rules (pre-commit):** commit runs ruff check/format and, for `frontend/` changes, eslint + vitest. Push runs backend pytest (needs MySQL + Redis). Do not bypass with `--no-verify` unless the human says so. CI (`.github/workflows/checks.yml`) runs the same checks
  - Setup once per clone, three separate commands (Windows PowerShell 5.1 has no `&&`): `uv sync --all-groups --frozen`, then `npm --prefix frontend ci` (the frontend hooks need `frontend/node_modules`), then `uv run pre-commit install`
  - Before pushing, start `mysql` and `redis` and stop the local `ai-worker` container (it takes Redis Stream jobs before the tests can read them)
  - Backend tests use their own `pair2care_test` DB (dropped and recreated each run). The push hook grants `DB_USER` access to it through the `mysql` container, using `DB_ROOT_PASSWORD` from `.env`

## 9. Never
- Never push directly to `main` or `develop`
- Never put API keys, passwords or tokens in code, docs, commits or PRs. Keep them in `.env`; `.env.example` holds key names only (the repo is public for 6 months)
- Never commit real patient or personal health data. Tests use fake data only
- Never log personal health data (name, contact, medical details)
- Never make big changes to someone else's folder or files without asking
- Never commit large data or model weights (`*.csv`, `*.pt`, `*.pkl`, ...); keep them in `.gitignore`. Small coefficient JSON files are the exception (`app/services/prediction/model_files/`, `ai_worker/tasks/model_files/`, team decision 12/23); training photos are never committed
