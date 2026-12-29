// frontend/src/navigation/historyState.ts
// 브라우저 기록(window.history.state)에 React Router가 넣는 값 { usr, key, idx } 다루기 (#275 CodeRabbit)
//  - usr : navigate(..., { state })로 넘긴 값. 새로고침해도 남아서, 한 번만 보여 줄 안내는 읽은 뒤 지워야 함
//  - idx : 이 탭에서 몇 번째 기록인지. 0이면 앞 화면이 없음 (새 탭에서 바로 연 경우, replace로 바뀐 경우 포함)
// navigate(..., { replace: true })로 지우면 key가 바뀌어서, key와 idx는 그대로 두고 usr만 지움

/** 이 탭에 돌아갈 앞 화면이 있는지 (navigate(-1)이 이 앱 안에서 움직이는지) */
export function hasPreviousEntry(state: unknown): boolean {
  if (!state || typeof state !== 'object') return false
  const { idx } = state as { idx?: unknown }
  return typeof idx === 'number' && idx > 0
}

/** usr(넘긴 값)만 비운 기록 상태. 비울 게 없으면 null (replaceState를 부르지 않게) */
export function withoutRouteState(state: unknown): Record<string, unknown> | null {
  if (!state || typeof state !== 'object') return null
  const current = state as Record<string, unknown>
  if (current.usr == null) return null
  return { ...current, usr: null }
}
