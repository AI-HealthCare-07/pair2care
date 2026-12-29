// frontend/src/pair/copyText.ts
// 글을 클립보드에 복사. 브라우저는 https와 localhost에서만 navigator.clipboard를 주고,
// 지금 테스트 서버는 http라 그 함수가 없음 → 예전 방식(textarea 선택 + execCommand)으로 한 번 더 시도 (12/8 폰에서 확인)
// shortcut: execCommand는 표준에서 빠지는 중이지만 모든 브라우저가 아직 지원, 서버를 https로 바꾸면 이 대체 경로는 지워도 됨

/** 복사됐으면 true, 둘 다 안 되면 false (화면이 "직접 복사" 안내를 띄우게) */
export async function copyText(text: string): Promise<boolean> {
  if (window.isSecureContext && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // 권한 거부 등 → 아래 대체 방식으로
    }
  }
  return copyWithSelection(text)
}

function copyWithSelection(text: string): boolean {
  // select()가 포커스를 임시 칸으로 옮겨서, 끝나면 누른 버튼으로 돌려 놓음 (키보드, 낭독기 사용자가 위치를 잃지 않게)
  const before = document.activeElement
  const area = document.createElement('textarea')
  area.value = text
  area.setAttribute('readonly', '') // 폰에서 키보드가 안 뜨게
  area.style.position = 'fixed'
  area.style.top = '0'
  area.style.opacity = '0'
  document.body.appendChild(area)
  try {
    area.select()
    area.setSelectionRange(0, text.length) // iOS Safari는 select()만으로 선택이 안 됨
    return document.execCommand('copy')
  } catch {
    return false
  } finally {
    area.remove()
    if (before instanceof HTMLElement && before.isConnected) before.focus({ preventScroll: true })
  }
}

/** 아직 만들어지는 중인 글(초대 링크)을 다 되면 복사. 버튼을 누른 그 순간에 불러야 함.
 *  사파리는 서버 응답을 기다린 뒤 복사하면 "누른 직후가 아님"으로 막아서, 누를 때 ClipboardItem에 약속(Promise)을 넘겨 둠.
 *  그게 안 되는 브라우저(http 서버 포함)는 글이 나온 뒤 copyText로 한 번 시도. 실패하면 false (화면이 복사 버튼을 안내) */
export async function copyWhenReady(textPromise: Promise<string>): Promise<boolean> {
  if (window.isSecureContext && navigator.clipboard?.write && typeof ClipboardItem === 'function') {
    try {
      const blob = textPromise.then((text) => new Blob([text], { type: 'text/plain' }))
      blob.catch(() => {}) // write가 먼저 거부되면 이 약속을 받는 곳이 없어 Uncaught가 남음 (#339 현지 리뷰)
      await navigator.clipboard.write([new ClipboardItem({ 'text/plain': blob })])
      return true
    } catch {
      // 거부되거나 글 만들기가 실패함 → 아래에서 한 번 더 (글 만들기 실패면 아래도 false)
    }
  }
  try {
    return await copyText(await textPromise)
  } catch {
    return false
  }
}
