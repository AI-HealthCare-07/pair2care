// frontend/src/auth/pendingInvite.ts
// 받은 초대 코드를 가입 설문 뒤까지 들고 가기 (#283 후속, 12/7 지연 님과 결정)
//  - 로그인 안 한 사람이나 가입 설문 전인 사람이 /invite/<코드>를 열면 가드가 로그인이나 설문으로 보내고,
//    로그인 화면의 "회원가입"을 누르면 돌아갈 주소(from)가 사라짐 → 가입 → 설문 → S-09 뒤에 초대로 갈 길이 없었음
//  - 그래서 가드가 초대 주소에서 다른 곳으로 보낼 때 코드를 이 탭의 sessionStorage에 잠깐 두고,
//    S-09가 "짝꿍 초대가 와 있어요" 카드로 이어 줌. 초대 화면을 열면 지움
//  - 탭을 닫으면 사라짐(일부러 localStorage 안 씀). 저장소를 못 쓰는 브라우저면 조용히 건너뜀 (지금과 같은 동작)

const KEY = 'pair2care.pendingInvite'

// 서버 초대 코드는 secrets.token_urlsafe(32) (api.md 8-2), 가짜 모드는 영문과 숫자. 그 밖의 값은 받지 않음
const CODE = /^[A-Za-z0-9_-]{1,128}$/
const INVITE_PATH = /^\/invite\/([^/]+)\/?$/

type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

function sessionStore(): Store | null {
  try {
    return typeof window === 'undefined' ? null : window.sessionStorage
  } catch {
    return null // 저장소를 막아 둔 브라우저는 꺼내는 것부터 오류
  }
}

/** /invite/<코드> 주소면 코드, 아니면 null */
export function inviteCodeFromPath(pathname: string): string | null {
  const match = INVITE_PATH.exec(pathname)
  if (!match) return null
  let code: string
  try {
    code = decodeURIComponent(match[1])
  } catch {
    return null
  }
  return CODE.test(code) ? code : null
}

export function savePendingInvite(code: string, store: Store | null = sessionStore()): void {
  if (!store || !CODE.test(code)) return
  try {
    store.setItem(KEY, code)
  } catch {
    // 저장 공간이 없거나 막혀 있으면 초대 이어 주기만 빠짐
  }
}

export function readPendingInvite(store: Store | null = sessionStore()): string | null {
  if (!store) return null
  try {
    const code = store.getItem(KEY)
    return code && CODE.test(code) ? code : null
  } catch {
    return null
  }
}

export function clearPendingInvite(store: Store | null = sessionStore()): void {
  try {
    store?.removeItem(KEY)
  } catch {
    // 지우지 못해도 다음 초대 화면에서 다시 지움
  }
}
