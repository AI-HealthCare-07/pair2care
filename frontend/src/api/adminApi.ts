// frontend/src/api/adminApi.ts
// 화면은 admin.ts, admin.mock.ts를 직접 부르지 않고 이 파일의 adminApi만 씀 (mealsApi.ts와 같은 방식).
// VITE_USE_MOCK=true면 가짜 데이터. 가짜 쪽은 동적 import라 운영 빌드에 안 들어감.
import * as real from './admin'
import type { Food } from './meals'

const useMock = import.meta.env.VITE_USE_MOCK === 'true'
const loadMock = () => import('./admin.mock')

export const adminApi = {
  summary: () => (useMock ? loadMock().then((m) => m.getAdminSummary()) : real.getAdminSummary()),
  usage: (days: real.UsagePeriod) => (useMock ? loadMock().then((m) => m.getAdminUsage(days)) : real.getAdminUsage(days)),
  listMeals: (...args: Parameters<typeof real.listAdminMeals>) =>
    useMock ? loadMock().then((m) => m.listAdminMeals(...args)) : real.listAdminMeals(...args),
  putLabel: (mealId: number, body: real.MealLabelBody, food?: Food) =>
    useMock ? loadMock().then((m) => m.putMealLabel(mealId, body, food)) : real.putMealLabel(mealId, body),
  listFoodCandidates: () => (useMock ? loadMock().then((m) => m.listFoodCandidates()) : real.listFoodCandidates()),
  putFoodCandidate: (...args: Parameters<typeof real.putFoodCandidate>) =>
    useMock ? loadMock().then((m) => m.putFoodCandidate(...args)) : real.putFoodCandidate(...args),
  listDeletionRequests: () => (useMock ? loadMock().then((m) => m.listDeletionRequests()) : real.listDeletionRequests()),
  processDeletionRequest: (id: number) =>
    useMock ? loadMock().then((m) => m.processDeletionRequest(id)) : real.processDeletionRequest(id),
  resolveMailCheck: (...args: Parameters<typeof real.resolveMailCheck>) =>
    useMock ? loadMock().then((m) => m.resolveMailCheck(...args)) : real.resolveMailCheck(...args),
  listMembers: (...args: Parameters<typeof real.listMembers>) =>
    useMock ? loadMock().then((m) => m.listMembers(...args)) : real.listMembers(...args),
  getMember: (id: number) => (useMock ? loadMock().then((m) => m.getMember(id)) : real.getMember(id)),
  listManagers: (...args: Parameters<typeof real.listManagers>) =>
    useMock ? loadMock().then((m) => m.listManagers(...args)) : real.listManagers(...args),
  changeAdminRole: (...args: Parameters<typeof real.changeAdminRole>) =>
    useMock ? loadMock().then((m) => m.changeAdminRole(...args)) : real.changeAdminRole(...args),
  listRoleEvents: (cursor?: number | null) =>
    useMock ? loadMock().then((m) => m.listRoleEvents(cursor)) : real.listRoleEvents(cursor),
  listAccessLogs: (...args: Parameters<typeof real.listAccessLogs>) =>
    useMock ? loadMock().then((m) => m.listAccessLogs(...args)) : real.listAccessLogs(...args),
}
