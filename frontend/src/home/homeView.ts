// frontend/src/home/homeView.ts
// 홈(S-12, Figma M05) 화면 규칙. 화면 컴포넌트는 이 결과만 보고 그림

import type { Disease, HealthAge, LatestPrediction, LatestPredictionsResponse, RiskLevel } from '../api/predictions'
import { healthAgeLine, type HealthAgeLine } from '../prediction/healthAge'
import { bloodPressureText, checkupHeading } from '../prediction/labels'
import { isSevere } from '../prediction/view'

const LEVEL_RANK: Record<RiskLevel, number> = { LOW: 0, CAUTION: 1, HIGH: 2 }
// 단계·건강 나이·점수가 다 같으면 당뇨 먼저
const DISEASE_RANK: Record<Disease, number> = { DIABETES: 0, HYPERTENSION: 1 }

// 건강 나이 높은 순서: 69세 초과 > 60대 > … > 30대 > 30세 미만 (decade와 out_of_range는 둘 중 하나만 값이 있음)
function ageRank(age: HealthAge | null): number {
  if (!age) return -1
  if (age.out_of_range === 'ABOVE') return 100
  if (age.out_of_range === 'BELOW') return 0
  return age.decade ?? -1
}

export interface HomeHealthAge {
  disease: Disease
  line: HealthAgeLine
}

/**
 * 홈 건강 나이는 "높은 쪽 하나"만: 단계 높은 쪽 → 건강 나이 높은 쪽 → 점수 높은 쪽 → 당뇨 (12/4 팀 결정).
 *  - 점수는 질환마다 기준(유병률)이 달라 서로 비교하기 어려워서, 같은 단계면 사용자가 보는 건강 나이로 먼저 비교
 *  - 11/25엔 단계 → 점수였음. 둘 다 낮음인데 점수 때문에 30대(낮게) 쪽이 40대(비슷) 대신 보이던 문제
 * 진단받은 질환은 MODEL 행이 없어서 자연히 빠짐 (7-3 priority_disease는 관리 중 우선이라 그대로 못 씀, #108 리뷰).
 * 건강 나이가 null인 행은 후보에서 빼고, 하나도 없으면 null → 카드 숨김
 */
export function pickHomeHealthAge(latest: LatestPredictionsResponse): HomeHealthAge | null {
  const candidates = latest.predictions.filter(
    (p): p is LatestPrediction & { score: number } => p.method === 'MODEL' && p.score !== null && healthAgeLine(p.health_age) !== null,
  )
  candidates.sort(
    (a, b) =>
      LEVEL_RANK[b.level] - LEVEL_RANK[a.level] ||
      ageRank(b.health_age) - ageRank(a.health_age) ||
      b.score - a.score ||
      DISEASE_RANK[a.disease] - DISEASE_RANK[b.disease],
  )
  const top = candidates[0]
  const line = top ? healthAgeLine(top.health_age) : null
  return top && line ? { disease: top.disease, line } : null
}

export interface HomeSevereBloodPressure {
  heading: string // 건강 나이가 없을 때 카드 제목. S-09 검진 줄 머리와 같음 ("검진 수치(2026.12.01) 기준")
  text: string // S-09와 같은 문장. 한쪽만 넣었으면 "수축기 혈압이 매우 높아요…"
}

/**
 * 혈압 SEVERE(180 또는 120 이상)면 홈에도 한 줄 (12/1 현영 v1.4.1 확인).
 * 진단받은 질환은 건강 나이 행이 없어 카드가 숨는데, 안전 문구까지 숨으면 안 돼서 5-2 checkup_bands만 따로 봄.
 * 판단은 S-09와 같은 view.ts isSevere, 임신 중이면 S-09처럼 검진 줄을 안 보임 (#225 현지 님 리뷰)
 */
export function homeSevereBloodPressure(latest: LatestPredictionsResponse): HomeSevereBloodPressure | null {
  const bands = latest.checkup_bands ?? null
  if (latest.skipped_reason === 'PREGNANT' || !bands?.blood_pressure || !isSevere(bands)) return null
  return { heading: checkupHeading(bands.checked_on), text: bloodPressureText(bands.blood_pressure) }
}

const WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토']

/** "11월 25일 수요일" (서울 기준 날짜) */
export function homeDateLabel(now: Date): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Seoul',
    month: 'numeric',
    day: 'numeric',
    weekday: 'short',
  }).formatToParts(now)
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? ''
  const weekday = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(get('weekday'))
  return `${get('month')}월 ${get('day')}일 ${WEEKDAYS[weekday]}요일`
}

/** 추천 본문의 [1] 같은 번호가 실제 출처 배열에 있는 것만 (서버도 맞추지만, 없는 번호를 링크로 만들지 않게) */
export function usedSources<T extends { number: number }>(content: string, sources: T[]): T[] {
  const cited = new Set([...content.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1])))
  return sources.filter((s) => cited.has(s.number))
}

/** 화면에 보일 추천 문장. [1]은 서버가 출처를 잇는 번호라 사용자에겐 안 보임 (출처는 아래 "출처 보기" 링크로) */
export const withoutCitations = (content: string): string => content.replace(/\s*\[\d+\]/g, '')

/** 챌린지가 하나도 없을 때 빈 카드 버튼 : 고르는 목록 대신 바로 만들기 화면으로 (화면 개선안 M05, 12/15) */
export const EMPTY_CHALLENGE_ACTION = { label: '챌린지 만들기', to: '/challenges/new' } as const

export interface TodayProgress {
  done: number
  total: number
}

/** 홈 맨 위 한 줄 : 오늘 챌린지를 얼마나 했는지 (12/23, 6주차 멘토링). 불러오는 중이거나 못 불러오면 null → 인사만 */
export function homeHeadline(progress: TodayProgress | null): string {
  if (!progress) return '오늘도 반가워요'
  const { done, total } = progress
  if (total === 0) return '새 챌린지를 시작해 볼까요?' // 전에 하던 챌린지가 끝난 사람도 보여서 "첫"이라 하지 않음
  if (done === 0) return '오늘 챌린지, 하나부터 해 볼까요?'
  return done === total ? '오늘 챌린지를 모두 했어요' : `오늘 챌린지 ${total}개 중 ${done}개 했어요`
}

/** 챌린지 로딩 칸은 처음 불러올 때만. 체크 뒤 다시 불러올 땐 보이던 목록을 그대로 둬서 아래 카드가 밀렸다 돌아오지 않게 (12/18 실기기) */
export const showsChallengeSkeleton = (loading: boolean, shownCount: number): boolean => loading && shownCount === 0

/**
 * 체크(또는 취소) 저장에 성공하면 그 줄만 먼저 바꿔 둠. 다시 불러오는 사이 체크 전 상태가 잠깐 보이던 것 (#533 현지 리뷰)
 * 서버 값은 다시 불러오면 덮어씀
 */
export function applyCheck<T extends { id: number; checked_today: boolean; this_week: { checked: number } }>(items: T[], id: number): T[] {
  return items.map((item) =>
    item.id === id
      ? { ...item, checked_today: !item.checked_today, this_week: { ...item.this_week, checked: item.this_week.checked + (item.checked_today ? -1 : 1) } }
      : item,
  )
}
