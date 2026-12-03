// frontend/src/auth/redirect.ts
// 로그인 뒤 어디로 보낼지. 가드가 /login으로 보낼 때 원래 주소를 state.from에 넣어 둠

const AUTH_PAGES = new Set(['/', '/login', '/signup'])

/**
 * 원래 보려던 주소가 있으면 거기로, 없으면 설문 여부로 홈 / 설문.
 * from은 우리 앱 안 주소(`/`로 시작, `//`로 시작하는 다른 사이트 주소는 안 됨)일 때만 씀.
 * 설문 전인데 from이 /home이어도 괜찮음: 가드가 다시 /onboarding으로 보냄
 */
export function afterLoginPath(from: unknown, hasHealthProfile: boolean): string {
  if (typeof from === 'string' && from.startsWith('/') && !from.startsWith('//')) {
    const pathname = from.split(/[?#]/)[0]
    if (!AUTH_PAGES.has(pathname)) return from
  }
  return hasHealthProfile ? '/home' : '/onboarding'
}

export const ONBOARDING_PATH = '/onboarding'
// 가입 설문 다음 화면 (S-06 → S-09, 11/27 결정)
export const AFTER_ONBOARDING_PATH = '/prediction'

/**
 * 로그인한 사람을 가드가 다른 곳으로 보낼지. 그대로 두면 null.
 * 설문 끝낸 사람이 /onboarding에 있으면 홈이 아니라 예측 화면으로 보냄: 설문 저장 직후 내 정보가
 * "설문 했음"으로 바뀌는 순간 주소가 아직 /onboarding이라, SurveyPage의 /prediction 이동보다
 * 이 가드가 먼저 걸림 (12/3 배포 서버에서 성은 발견, 현지 분석). 다시 저장하면 409라 설문 화면엔 두지 않음.
 * skipDoneCheck는 가짜 모드용 (가짜 내 정보는 설문 끝낸 사람이라 설문 화면을 볼 방법이 없어짐)
 */
export function guardRedirect(pathname: string, hasHealthProfile: boolean, skipDoneCheck = false): string | null {
  const onOnboarding = pathname === ONBOARDING_PATH
  if (!hasHealthProfile && !onOnboarding) return ONBOARDING_PATH // 설문 안 한 사람
  if (hasHealthProfile && onOnboarding && !skipDoneCheck) return AFTER_ONBOARDING_PATH
  return null
}

/** location.state에서 from 꺼내기 (모양이 다르면 undefined) */
export function fromState(state: unknown): unknown {
  return typeof state === 'object' && state !== null && 'from' in state ? (state as { from: unknown }).from : undefined
}
