// 이메일로 보낸 초대가 누구에게 간 것인지 이 기기에만 적어 둠 (12/21 지연 QA)
//  - 서버는 받는 사람을 내려주지 않음 : 가입 여부가 드러나지 않게 (api.md 8-5). 그래서 내가 입력한 주소를 pair_id로 찾음
//  - 목록을 받을 때마다 끝난 초대(취소, 수락, 만료)의 주소는 지우고, 로그아웃하면 모두 지움
//  - 다른 기기나 다시 로그인한 뒤에는 주소가 없음 → 화면은 보낸 시각으로 구분

const KEY = 'pair2care.sentInvites'

type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

function localStore(): Store | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage
  } catch {
    return null // 저장소를 막아 둔 브라우저는 꺼내는 것부터 오류
  }
}

/** pair_id → 받는 이메일 */
export function readSentInvites(store: Store | null = localStore()): Record<string, string> {
  try {
    const saved: unknown = JSON.parse(store?.getItem(KEY) ?? '{}')
    if (typeof saved !== 'object' || saved === null) return {}
    return Object.fromEntries(Object.entries(saved).filter(([, email]) => typeof email === 'string'))
  } catch {
    return {}
  }
}

function write(emails: Record<string, string>, store: Store | null): void {
  try {
    if (Object.keys(emails).length === 0) store?.removeItem(KEY)
    else store?.setItem(KEY, JSON.stringify(emails))
  } catch {
    // 저장하지 못하면 주소 대신 보낸 시각만 보임
  }
}

export function saveSentInvite(pairId: number, email: string, store: Store | null = localStore()): void {
  write({ ...readSentInvites(store), [pairId]: email }, store)
}

/** 목록에 없는 초대의 주소를 지우고 남은 것을 돌려줌.
 *  known : 목록을 부르기 전에 있던 pair_id. 부르는 사이 다른 탭에서 보낸 초대는 이 목록에 없어도 지우지 않음 (#554 CodeRabbit) */
export function keepSentInvites(pairIds: number[], known: string[], store: Store | null = localStore()): Record<string, string> {
  const alive = new Set(pairIds.map(String))
  const ended = new Set(known.filter((id) => !alive.has(id)))
  const kept = Object.fromEntries(Object.entries(readSentInvites(store)).filter(([id]) => !ended.has(id)))
  write(kept, store)
  return kept
}

export function clearSentInvites(store: Store | null = localStore()): void {
  write({}, store)
}
