// frontend/src/api/admin.mock.ts
// 백엔드 없이 백오피스 화면을 볼 때 쓰는 가짜 데이터 (admin.ts와 함수 이름, 시그니처가 같음).
// 사진은 실제 사용자 사진을 쓰지 않으려고 음식 이름을 적은 색 그림으로 대신함. 음식 id는 meals.mock.ts 18종과 같음.
import { RoleChangeError } from './admin'
import type {
  AccessLog,
  AccessLogList,
  AccessLogQuery,
  AdminMealItem,
  AdminMealLabel,
  AdminMealList,
  AdminSummary,
  DeletionRequest,
  FoodCandidateItem,
  FoodNutrition,
  LabeledFilter,
  Manager,
  ManagerCounts,
  ManagerList,
  MealLabelBody,
  Member,
  MemberDetail,
  MemberList,
  MemberQuery,
  UsageDetail,
  UsagePeriod,
  UsageStep,
  UsageSummary,
  RoleChangeBody,
  RoleEvent,
  RoleEventList,
} from './admin'
import { dateInSeoul } from './challenges'
import { MealApiError, type Food } from './meals'
import { fetchMe, type AdminRole } from './users'

const PAGE_SIZE = 4
const wait = (ms = 250) => new Promise<void>((resolve) => setTimeout(resolve, ms))

function picture(text: string, color: string): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="327" height="190"><rect width="100%" height="100%" fill="${color}"/><text x="50%" y="50%" font-size="22" font-family="sans-serif" fill="#fff" text-anchor="middle" dominant-baseline="middle">${text}</text></svg>`
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}

const at = (day: number, hhmm: string) => `2026-12-${String(day).padStart(2, '0')}T${hhmm}:00+09:00`

let items: AdminMealItem[] = [
  {
    meal_id: 49, image_url: picture('휘핑크림 음료 사진', '#8a6d5b'), eaten_at: at(16, '16:30'), status: 'COMPLETED',
    model_version: 'food-cls-v3', candidates: [], is_food_suspect: true,
    chosen_food: { id: 901, name: '카페라떼' }, mismatch: true, label: null,
  },
  {
    meal_id: 48, image_url: picture('쫀득이 사진', '#a0522d'), eaten_at: at(16, '15:10'), status: 'COMPLETED',
    model_version: 'food-cls-v2',
    candidates: [{ food_id: 14, name: '육개장', score: 0.41 }, { food_id: 6, name: '닭개장', score: 0.22 }, { food_id: 4, name: '김치찌개', score: 0.09 }],
    is_food_suspect: false, chosen_food: null, mismatch: false, label: null,
  },
  {
    meal_id: 47, image_url: picture('짬뽕 사진', '#b83b2e'), eaten_at: at(16, '12:20'), status: 'COMPLETED',
    model_version: 'food-cls-v2',
    candidates: [{ food_id: 14, name: '육개장', score: 0.48 }, { food_id: 16, name: '짬뽕', score: 0.37 }, { food_id: 4, name: '김치찌개', score: 0.05 }],
    is_food_suspect: false, chosen_food: { id: 16, name: '짬뽕' }, mismatch: true, label: null,
  },
  {
    meal_id: 45, image_url: picture('흐린 사진', '#7a7f99'), eaten_at: at(15, '19:00'), status: 'FAILED',
    model_version: null, candidates: [], is_food_suspect: false, chosen_food: null, mismatch: false, label: null,
  },
  {
    meal_id: 44, image_url: picture('냉면 사진', '#4a6fd1'), eaten_at: at(15, '13:00'), status: 'COMPLETED',
    model_version: 'food-cls-v2',
    candidates: [{ food_id: 5, name: '냉면', score: 0.91 }, { food_id: 15, name: '잔치국수', score: 0.04 }, { food_id: 17, name: '칼국수', score: 0.01 }],
    is_food_suspect: false, chosen_food: { id: 5, name: '냉면' }, mismatch: false, label: null,
  },
  {
    meal_id: 40, image_url: picture('떡볶이 사진', '#c0392b'), eaten_at: at(14, '18:30'), status: 'COMPLETED',
    model_version: 'food-cls-v2',
    candidates: [{ food_id: 4, name: '김치찌개', score: 0.33 }, { food_id: 16, name: '짬뽕', score: 0.21 }, { food_id: 14, name: '육개장', score: 0.18 }],
    is_food_suspect: false, chosen_food: null, mismatch: false,
    label: { name: '떡볶이', food: null, labeled_at: at(15, '10:00') },
  },
]

function matches(item: AdminMealItem, labeled: LabeledFilter): boolean {
  if (labeled === 'all') return true
  return labeled === 'labeled' ? item.label !== null : item.label === null
}

export async function listAdminMeals(labeled: LabeledFilter, beforeId?: number | null): Promise<AdminMealList> {
  await wait()
  const rows = items.filter((item) => matches(item, labeled) && (!beforeId || item.meal_id < beforeId))
  const page = rows.slice(0, PAGE_SIZE)
  return {
    items: JSON.parse(JSON.stringify(page)) as AdminMealItem[],
    next_before_id: rows.length > PAGE_SIZE ? page[page.length - 1].meal_id : null,
  }
}

export async function putMealLabel(mealId: number, body: MealLabelBody, food?: Food): Promise<AdminMealLabel> {
  await wait()
  const name = body.name.trim()
  if (!name || name.length > 50 || name.includes('/')) throw new MealApiError(422, '요청을 처리하지 못했어요.')
  const item = items.find((row) => row.meal_id === mealId)
  if (!item) throw new MealApiError(404, '식단 기록을 찾을 수 없어요.')
  const label: AdminMealLabel = {
    name,
    food: food ? { id: food.id, name: food.model_label ?? food.name } : null,
    labeled_at: new Date().toISOString(),
  }
  items = items.map((row) => (row.meal_id === mealId ? { ...row, label } : row))
  return label
}

// ─────────────────────────────────────────────
// 14-3, 14-4 새 음식 후보 (가짜). 영양값은 화면 확인용 숫자라 식약처 값이 아님
// ─────────────────────────────────────────────

let candidates: FoodCandidateItem[] = [
  { name: '쫀득이', photo_count: 3, nutrition: null },
  {
    name: '떡볶이', photo_count: 2,
    nutrition: {
      mfds_code: 'MOCK-0001', serving_size: 200, serving_unit: 'G', kcal: 300, carbs_g: 60, sugar_g: 12,
      sodium_mg: 900, protein_g: 6, fat_g: null, updated_at: at(15, '11:00'),
    },
  },
]

// 14-15 이용 현황 (가짜). 대시보드 카드도 같은 숫자를 씀
const AGREED = 24
const zero = { member_count: 0, use_count: 0 }

function usageOfDay(ago: number): UsageSummary['steps'] {
  const opened = ago % 11 === 8 ? 0 : [3, 5, 2, 4, 6, 1, 4][ago % 7]
  const picked = Math.max(0, opened - (ago % 3))
  const asked = [2, 0, 3, 1, 4][ago % 5]
  const survey = ago % 4 === 1 ? 2 : 0
  const count = (member_count: number, extra: number) => ({ member_count, use_count: member_count && member_count + extra })
  return {
    CHALLENGE_TAB_OPENED: count(opened && opened + 2, 6),
    CHALLENGE_OPENED: count(opened, 2),
    CHALLENGE_HABIT_PICKED: count(picked, 1),
    CHALLENGE_CREATED: count(Math.max(0, picked - 1), 0),
    CHAT_OPENED: count(asked && asked + 1, 3),
    CHAT_ASKED: count(asked, 5),
    SURVEY_OPENED: count(survey, 1),
    SURVEY_COMPLETED: count(survey && survey - (ago % 8 === 1 ? 1 : 0), 0),
  }
}

function usageOf(days: number): UsageDetail {
  const daily = Array.from({ length: days }, (_, i) => ({
    date: dateInSeoul(i - days + 1),
    steps: usageOfDay(days - 1 - i),
  }))
  const steps = Object.fromEntries(
    (Object.keys(daily[0].steps) as UsageStep[]).map((step) => {
      const sum = daily.reduce(
        (a, day) => ({
          member_count: a.member_count + day.steps[step].member_count,
          use_count: a.use_count + day.steps[step].use_count,
        }),
        zero,
      )
      // 여러 날 온 사람은 한 번만 세니 날짜별 합보다 작게
      return [step, { ...sum, member_count: Math.min(sum.member_count, Math.round((AGREED * sum.member_count) / (sum.member_count + 15))) }]
    }),
  ) as UsageSummary['steps']
  return { since: daily[0].date, agreed_count: AGREED, steps, daily }
}

export async function getAdminUsage(days: UsagePeriod): Promise<UsageDetail> {
  await wait()
  return usageOf(days)
}

export async function getAdminSummary(): Promise<AdminSummary> {
  await wait()
  const unlabeled = items.filter((item) => item.label === null)
  const everyone = listOf({ kind: 'MEMBER' })
  const isSuper = (await fetchMe()).admin_role === 'SUPER_ADMIN'
  return {
    unlabeled_meals: unlabeled.length,
    mismatch_meals: unlabeled.filter((item) => item.mismatch).length,
    labeled_meals: items.length - unlabeled.length,
    food_candidates: candidates.length,
    candidates_without_nutrition: candidates.filter((c) => c.nutrition === null).length,
    deletion_requests: deletions.filter((row) => row.status !== 'DONE').length,
    member_count: everyone.length,
    joined_today_count: everyone.filter((row) => seoulDay(row.created_at) === dateInSeoul()).length,
    ...(isSuper && {
      mail_check_count: deletions.filter((row) => row.status === 'MAIL_CHECK').length,
      manager_counts: managerCounts(),
    }),
    usage: usageOf(7),
  }
}

export async function listFoodCandidates(): Promise<FoodCandidateItem[]> {
  await wait()
  // 라벨에서 새로 생긴 18종 밖 이름도 보이게 (가짜 사진 라벨과 맞춤)
  for (const item of items) {
    if (item.label && !item.label.food && !candidates.some((c) => c.name === item.label?.name)) {
      candidates = [...candidates, { name: item.label.name, photo_count: 1, nutrition: null }]
    }
  }
  return JSON.parse(JSON.stringify(candidates)) as FoodCandidateItem[]
}

export async function putFoodCandidate(name: string, body: FoodNutrition): Promise<FoodCandidateItem['nutrition']> {
  await wait()
  if (!body.mfds_code.trim() || !(body.serving_size > 0)) throw new MealApiError(422, '요청을 처리하지 못했어요.')
  const nutrition = { ...body, mfds_code: body.mfds_code.trim(), updated_at: new Date().toISOString() }
  candidates = candidates.map((c) => (c.name === name ? { ...c, nutrition } : c))
  return nutrition
}

// ─────────────────────────────────────────────
// 14-5, 14-6 계정 삭제 요청 (가짜). 41번은 처음 누르면 메일이 실패해서 "덜 끝남"을 볼 수 있음
// ─────────────────────────────────────────────

let deletions: DeletionRequest[] = [
  { id: 1, user_id: 41, masked_email: 'ab***@example.com', status: 'REQUESTED', requested_at: at(21, '09:30'), erased_at: null },
  { id: 2, user_id: 52, masked_email: 'ha***@example.com', status: 'REQUESTED', requested_at: at(22, '10:10'), erased_at: null },
  { id: 5, user_id: 4, masked_email: 'fo***@mail.test', status: 'REQUESTED', requested_at: at(22, '11:20'), erased_at: null },
  { id: 4, user_id: 33, masked_email: 'we***@example.com', status: 'MAIL_CHECK', requested_at: at(20, '11:00'), erased_at: at(20, '13:10') },
  { id: 3, user_id: 17, masked_email: null, status: 'DONE', requested_at: at(18, '14:00'), erased_at: at(18, '16:20') },
]

export async function listDeletionRequests(): Promise<DeletionRequest[]> {
  await wait()
  return deletions.map((row) => ({ ...row }))
}

export async function processDeletionRequest(id: number): Promise<DeletionRequest> {
  await wait()
  const before = deletions.find((row) => row.id === id)
  if (!before) throw new MealApiError(404, '삭제 요청을 찾을 수 없어요.')
  const isMailFailed = before.user_id === 41 && before.status === 'REQUESTED'
  const after: DeletionRequest = {
    ...before,
    masked_email: null,
    status: isMailFailed ? 'INCOMPLETE' : 'DONE',
    erased_at: before.erased_at ?? new Date().toISOString(),
  }
  deletions = deletions.map((row) => (row.id === id ? after : row))
  if (isMailFailed) throw new MealApiError(503, '계정과 사진은 지웠는데 완료 메일을 보내지 못했어요. 잠시 뒤 다시 눌러 주세요.')
  return after
}

export async function resolveMailCheck(id: number, wasSent: boolean): Promise<DeletionRequest> {
  if (!wasSent) return processDeletionRequest(id)
  await wait()
  deletions = deletions.map((row) => (row.id === id ? { ...row, masked_email: null, status: 'DONE' } : row))
  return deletions.find((row) => row.id === id)!
}

// ─────────────────────────────────────────────
// 14-7 ~ 14-10 회원 현황, 관리자 현황 (가짜). 41번과 52번은 위 삭제 요청과 같은 사람
// ─────────────────────────────────────────────

const LIST_SIZE = 20
const NAMES = ['걷는 하루', '물 한 잔', '아침 산책', '저염 도전', '계단 오르기', '가벼운 저녁']
const seoulDay = (iso: string) => new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Seoul' })

let members: Member[] = Array.from({ length: 48 }, (_, i): Member => {
  const id = 60 - i
  const isTest = i % 12 === 5
  return {
    id,
    nickname: id === 57 ? '매일아침일곱시에일어나서한강을따라천천히걷는사람입니다' : NAMES[id % NAMES.length],
    email: `${id === 58 ? 'a.very.long.mailbox.name' : 'member'}${id}@${isTest ? 'example.com' : 'mail.test'}`,
    kind: isTest ? 'TEST' : 'MEMBER',
    // 두 사람씩 같은 시각에 가입. 0번과 1번은 오늘
    created_at: new Date(Date.now() - Math.floor(i / 2) * 86_400_000).toISOString(),
    last_login: id % 5 === 0 ? null : new Date(Date.now() - (i % 9) * 3_600_000).toISOString(),
    status: id === 41 || id === 52 ? 'DELETION_REQUESTED' : 'ACTIVE',
  }
})

let managers: Manager[] = [
  { id: 9, nickname: '현황 보기', email: 'viewer@mail.test', admin_role: 'VIEWER', last_login: null, role_assigned_at: null, role_version: 0, deletion_request_id: null },
  { id: 6, nickname: '사진 담당', email: 'photo.manager@mail.test', admin_role: 'ADMIN', last_login: at(21, '18:20'), role_assigned_at: null, role_version: 0, deletion_request_id: null },
  { id: 4, nickname: '음식 담당', email: 'food@mail.test', admin_role: 'ADMIN', last_login: at(19, '09:05'), role_assigned_at: null, role_version: 0, deletion_request_id: 5 },
  { id: 1, nickname: '데모', email: 'demo@example.com', admin_role: 'SUPER_ADMIN', last_login: at(22, '09:00'), role_assigned_at: null, role_version: 0, deletion_request_id: null },
]

function listOf(query: MemberQuery): Member[] {
  return members.filter((row) => {
    const deletion = deletions.find((d) => d.user_id === row.id)
    const day = seoulDay(row.created_at)
    return (
      row.kind === query.kind &&
      !deletion?.erased_at && // 지운 계정은 목록에 없음
      (!query.joined_from || day >= query.joined_from) &&
      (!query.joined_to || day <= query.joined_to) &&
      (query.member_id === undefined || row.id === query.member_id) &&
      (query.nickname === undefined || row.nickname.includes(query.nickname))
    )
  })
}

const managerCounts = (): ManagerCounts => {
  const count = (role: AdminRole) => managers.filter((row) => row.admin_role === role).length
  return { SUPER_ADMIN: count('SUPER_ADMIN'), ADMIN: count('ADMIN'), VIEWER: count('VIEWER') }
}

async function superOnly() {
  await wait()
  if ((await fetchMe()).admin_role !== 'SUPER_ADMIN') throw new MealApiError(403, '이 기능을 쓸 권한이 없어요.')
}

export async function listMembers(query: MemberQuery, cursor?: number | null): Promise<MemberList> {
  await superOnly()
  const rows = listOf(query).filter((row) => !cursor || row.id < cursor)
  const page = rows.slice(0, LIST_SIZE)
  return { items: page, next_cursor: rows.length > LIST_SIZE ? page[page.length - 1].id : null }
}

export async function getMember(id: number): Promise<MemberDetail> {
  await superOnly()
  const deletion = deletions.find((row) => row.user_id === id)
  const member = members.find((row) => row.id === id)
  if (!member || deletion?.erased_at) throw new MealApiError(404, '계정을 찾을 수 없어요.')
  return {
    ...member,
    notifications_enabled: id % 3 !== 0,
    has_push_subscription: id % 2 === 0,
    deletion_request_id: deletion?.id ?? null,
    role_version: roleEvents.filter((row) => row.target_id === id).length,
  }
}

export async function listManagers(role: AdminRole | null, cursor?: number | null): Promise<ManagerList> {
  await superOnly()
  return {
    items: managers.filter((row) => (!role || row.admin_role === role) && (!cursor || row.id < cursor)),
    next_cursor: null,
    manager_counts: managerCounts(),
    inactive_manager_count: 0,
  }
}

// 14-11, 14-12 역할 변경과 이력 (가짜). 비밀번호가 "wrong"이면 틀린 것으로 보고 5번째부터 잠금
let wrongCount = 0
let roleEvents: RoleEvent[] = [
  { id: 2, actor_id: 1, target_id: 23, old_role: 'VIEWER', new_role: null, reason_code: 'REVOKE', changed_at: at(21, '17:40') },
  { id: 1, actor_id: 1, target_id: 23, old_role: null, new_role: 'VIEWER', reason_code: 'ASSIGN', changed_at: at(20, '10:05') },
]

export async function changeAdminRole(id: number, body: RoleChangeBody): Promise<void> {
  await superOnly()
  const manager = managers.find((row) => row.id === id)
  const member = members.find((row) => row.id === id)
  const person = manager ?? member
  if (!person) throw new RoleChangeError(404, '계정을 찾을 수 없어요.', null)
  if (manager?.admin_role === 'SUPER_ADMIN')
    throw new RoleChangeError(409, '총괄 권한은 이 화면에서 바꿀 수 없어요.', 'PROTECTED_ROLE')
  if (body.current_password === 'wrong') wrongCount += 1
  if (wrongCount >= 5)
    throw new RoleChangeError(429, '비밀번호를 5번 틀려서 10분 뒤에 다시 시도할 수 있어요.', 'REAUTH_LOCKED', 600)
  if (body.current_password === 'wrong')
    throw new RoleChangeError(403, '비밀번호를 다시 확인해 주세요.', 'REAUTH_FAILED')
  wrongCount = 0
  const version = roleEvents.filter((row) => row.target_id === id).length
  const oldRole = manager?.admin_role ?? null
  if (body.expected_version !== version || body.expected_role !== oldRole)
    throw new RoleChangeError(409, '다른 작업으로 권한이 바뀌었어요. 지금 권한을 다시 확인해 주세요.', 'ROLE_CONFLICT')
  const deletion = deletions.find((row) => row.user_id === id)
  if (body.new_role && deletion)
    throw new RoleChangeError(409, '삭제 요청이 있어요. 관리자 권한을 새로 지정하거나 변경할 수 없어요.', 'DELETION_PENDING')

  const changedAt = new Date().toISOString()
  roleEvents = [
    { id: roleEvents.length + 1, actor_id: 1, target_id: id, old_role: oldRole, new_role: body.new_role, reason_code: body.reason_code, changed_at: changedAt },
    ...roleEvents,
  ]
  const { nickname, email, last_login } = person
  managers = managers.filter((row) => row.id !== id)
  members = members.filter((row) => row.id !== id)
  if (body.new_role)
    managers = [
      ...managers,
      { id, nickname, email, last_login, admin_role: body.new_role, role_assigned_at: changedAt, role_version: version + 1, deletion_request_id: null },
    ].sort((a, b) => b.id - a.id)
  else
    members = [
      ...members,
      { id, nickname, email, last_login, kind: 'MEMBER' as const, created_at: at(1, '09:00'), status: deletion ? ('DELETION_REQUESTED' as const) : ('ACTIVE' as const) },
    ].sort((a, b) => b.id - a.id)
}

export async function listRoleEvents(cursor?: number | null): Promise<RoleEventList> {
  await superOnly()
  const rows = roleEvents.filter((row) => !cursor || row.id < cursor)
  const page = rows.slice(0, LIST_SIZE)
  return { items: page, next_cursor: rows.length > LIST_SIZE ? page[page.length - 1].id : null }
}

// 14-13 접속기록 (가짜). 권한 없음, 대상 있음, 결과 모름, 긴 IPv6가 하나씩 보이게
const ACCESS_SAMPLES: Pick<AccessLog, 'user_id' | 'target_id' | 'action' | 'ip' | 'status_code'>[] = [
  { user_id: 1, target_id: 41, action: 'GET_MEMBER', ip: '203.0.113.7', status_code: 200 },
  { user_id: 1, target_id: 23, action: 'CHANGE_ADMIN_ROLE', ip: '203.0.113.7', status_code: 200 },
  { user_id: 33, target_id: null, action: 'GET_SUMMARY', ip: '198.51.100.24', status_code: 403 },
  { user_id: 1, target_id: 52, action: 'PROCESS_DELETION_REQUEST', ip: '203.0.113.7', status_code: null },
  { user_id: 6, target_id: null, action: 'PUT_MEAL_LABEL', ip: '2001:0db8:85a3:0000:0000:8a2e:0370:7334', status_code: 200 },
  { user_id: 1, target_id: 52, action: 'PROCESS_DELETION_REQUEST', ip: '203.0.113.7', status_code: 503 },
  { user_id: 1, target_id: null, action: 'SEARCH_MEMBERS', ip: '203.0.113.7', status_code: 200 },
]
const accessLogs = Array.from({ length: 45 }, (_, i): AccessLog => ({
  ...ACCESS_SAMPLES[i % ACCESS_SAMPLES.length],
  id: 45 - i,
  created_at: new Date(Date.now() - i * 3 * 3_600_000).toISOString(),
}))

export async function listAccessLogs(query: AccessLogQuery, cursor?: number | null): Promise<AccessLogList> {
  await superOnly()
  const rows = accessLogs.filter((row) => {
    const day = seoulDay(row.created_at)
    return (
      (!cursor || row.id < cursor) &&
      (query.user_id === undefined || row.user_id === query.user_id) &&
      (!query.date_from || day >= query.date_from) &&
      (!query.date_to || day <= query.date_to)
    )
  })
  const page = rows.slice(0, LIST_SIZE)
  return { items: page, next_cursor: rows.length > LIST_SIZE ? page[page.length - 1].id : null }
}
