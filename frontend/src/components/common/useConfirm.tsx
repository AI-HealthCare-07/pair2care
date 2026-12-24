// frontend/src/components/common/useConfirm.tsx
// 브라우저 확인 창(window.confirm) 대신 쓰는 앱 모양 확인 모달 (12/17 멘토 피드백 : 얼럿 창 없게)
//  - <dialog>.showModal() : 맨 위 층(top layer)에 떠서 z-index가 필요 없고, 포커스가 모달 안에 갇히고 Esc로 닫힘
//  - 쓰는 법 : const [ask, confirmDialog] = useConfirm()
//             if (!(await ask({ message: '...', confirmLabel: '지우기' }))) return
//             ... 화면 JSX 안에 {confirmDialog}

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import Button from './Button'
import './common.css'

interface Ask {
  message: string
  confirmLabel?: string // 기본 '확인'. 무엇을 하는 버튼인지 동사로 ("끝내기", "저장하기")
  cancelLabel?: string // 기본 '취소'
  content?: ReactNode // 문구와 버튼 사이에 넣을 것 (보기 고르기 등)
}

export function useConfirm() {
  const [ask, setAsk] = useState<(Ask & { resolve: (ok: boolean) => void }) | null>(null)
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!ask || !dialog || dialog.open) return
    dialog.showModal()
    dialog.focus() // 버튼에 두면 아이폰이 손으로 열어도 포커스 테두리를 그려 취소가 두 겹으로 보임 (12/22 QA)
  }, [ask])

  const open = useCallback((next: Ask) => new Promise<boolean>((resolve) => setAsk({ ...next, resolve })), [])

  // close()를 불러야 브라우저가 모달을 연 버튼으로 포커스를 돌려줌. 바로 지우면 포커스가 body로 감 (#504 현지 리뷰)
  const close = (ok: boolean) => {
    dialogRef.current?.close()
    ask?.resolve(ok)
    setAsk(null)
  }

  // 묻는 문장(첫 '?'까지)과 덧붙이는 설명을 줄을 나눠 보여 줌 (12/17 지연 님 의견)
  const split = ask ? ask.message.indexOf('? ') : -1
  const question = ask && split >= 0 ? ask.message.slice(0, split + 1) : ask?.message
  const detail = ask && split >= 0 ? ask.message.slice(split + 2) : null

  const dialog = ask && (
    // Esc는 cancel 이벤트 : 브라우저가 닫기 전에 "아니오"로 처리
    <dialog
      ref={dialogRef}
      className="ui-confirm"
      tabIndex={-1}
      aria-labelledby="ui-confirm-message"
      onCancel={(event) => {
        event.preventDefault()
        close(false)
      }}
    >
      <p id="ui-confirm-message" className="ui-confirm__message">
        <strong>{question}</strong>
        {detail && <span className="ui-confirm__detail">{detail}</span>}
      </p>
      {ask.content}
      <div className="ui-confirm__actions">
        <Button variant="secondary" onClick={() => close(false)}>
          {ask.cancelLabel ?? '취소'}
        </Button>
        <Button onClick={() => close(true)}>{ask.confirmLabel ?? '확인'}</Button>
      </div>
    </dialog>
  )

  return [open, dialog] as const
}
