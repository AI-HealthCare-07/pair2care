// frontend/src/components/meal/PhotoCropModal.tsx
// 식단 사진을 올리기 전에 기록할 음식 부분만 고름 (12/22 QA). 처음에는 사진 전체라 그대로 올려도 됨
//  - 네모 안을 끌면 옮겨지고, 모서리를 끌면 크기가 바뀜. 키보드는 방향키
//  - 올린 뒤에 다시 자르면 식단 기록이 하나 더 생겨서 올리기 전에 고름

import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import Button from '../common/Button'
import { cropPhoto, FULL_BOX, isFullBox, minRatio, moveBox, resizeBox, type Corner, type CropBox } from './photoCrop'

const CORNERS: [Corner, string][] = [
  ['tl', '왼쪽 위'],
  ['tr', '오른쪽 위'],
  ['bl', '왼쪽 아래'],
  ['br', '오른쪽 아래'],
]
const KEYS: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
const KEY_STEP = 0.03

interface Props {
  file: File
  /** file의 object URL. 만들고 지우는 일은 부르는 쪽이 함 */
  url: string
  onDone: (file: File) => void
  onClose: () => void
}

export default function PhotoCropModal({ file, url, onDone, onClose }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const imageRef = useRef<HTMLImageElement>(null)
  const drag = useRef<{ id: number; x: number; y: number; box: CropBox } | null>(null)
  const [box, setBox] = useState(FULL_BOX)
  const [ready, setReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const full = isFullBox(box)

  useLayoutEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) {
      dialog.showModal()
      dialog.focus() // useConfirm과 같은 이유
    }
    return () => dialog?.close()
  }, [])

  function change(from: CropBox, corner: Corner | null, dx: number, dy: number) {
    const image = imageRef.current
    if (!image) return
    setError(false)
    setBox(
      corner
        ? resizeBox(from, corner, dx, dy, minRatio(image.naturalWidth, image.width), minRatio(image.naturalHeight, image.height))
        : moveBox(from, dx, dy),
    )
  }

  // 모서리에서 난 이벤트도 네모까지 올라와서 여기서 한 번에 받음
  const cornerOf = (target: EventTarget) => ((target as HTMLElement).dataset.corner as Corner | undefined) ?? null

  function handlePointerDown(event: PointerEvent<HTMLElement>) {
    if (drag.current || event.button !== 0) return // 두 번째 손가락, 오른쪽 버튼은 무시
    ;(event.target as HTMLElement).setPointerCapture(event.pointerId)
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY, box }
  }

  function handlePointerMove(event: PointerEvent<HTMLElement>) {
    const start = drag.current
    const image = imageRef.current
    if (!start || !image || start.id !== event.pointerId) return
    change(start.box, cornerOf(event.target), (event.clientX - start.x) / image.width, (event.clientY - start.y) / image.height)
  }

  function handlePointerEnd(event: PointerEvent<HTMLElement>) {
    if (drag.current?.id === event.pointerId) drag.current = null
  }

  function handleKeyDown(event: KeyboardEvent<HTMLElement>) {
    const step = KEYS[event.key]
    if (!step) return
    event.preventDefault()
    change(box, cornerOf(event.target), step[0] * KEY_STEP, step[1] * KEY_STEP)
  }

  async function handleDone() {
    if (full || !imageRef.current) return onDone(file)
    setBusy(true)
    const cropped = await cropPhoto(imageRef.current, box).catch(() => null)
    setBusy(false)
    if (cropped) onDone(cropped)
    else setError(true)
  }

  const place = { left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%`, height: `${box.h * 100}%` }

  return (
    <dialog
      ref={dialogRef}
      className="meal-crop"
      tabIndex={-1}
      aria-labelledby="meal-crop-title"
      onCancel={(event) => {
        event.preventDefault()
        if (!busy) onClose() // 자르는 중에 닫으면 닫힌 뒤에 올라감 (#587 현지 리뷰)
      }}
    >
      <div>
        <h2 id="meal-crop-title" className="meal-crop__title">기록할 음식만 골라 주세요</h2>
        <p className="meal-crop__desc">
          모서리를 끌어 음식 하나만 담아 주세요.
          <br />
          한 가지만 찍었다면 그대로 올려도 돼요.
        </p>
      </div>
      <div className="meal-crop__stage">
        <div className="meal-crop__photo">
          {/* 브라우저가 못 여는 사진은 원본을 올려 서버 안내를 받음 */}
          <img ref={imageRef} src={url} alt="고른 사진" draggable={false} onLoad={() => setReady(true)} onError={() => onDone(file)} />
          {ready && <span className="meal-crop__shade" style={place} aria-hidden="true" />}
        </div>
        {ready && (
          <div
            className="meal-crop__box"
            style={place}
            role="group"
            tabIndex={0}
            aria-label="기록할 음식 부분. 방향키로 옮길 수 있어요"
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onLostPointerCapture={handlePointerEnd}
            onKeyDown={handleKeyDown}
          >
            {CORNERS.map(([corner, name]) => (
              <button
                key={corner}
                type="button"
                className={`meal-crop__corner meal-crop__corner--${corner}`}
                aria-label={`${name} 모서리. 방향키로 크기를 바꿀 수 있어요`}
                data-corner={corner}
              />
            ))}
          </div>
        )}
      </div>
      {error && (
        <p className="meal-status meal-status--error" role="alert">
          사진을 자르지 못했어요. 네모를 사진 전체로 넓혀서 올려 주세요.
        </p>
      )}
      <div className="meal-crop__actions">
        <Button variant="secondary" onClick={onClose} disabled={busy}>취소</Button>
        <Button onClick={() => void handleDone()} loading={busy} disabled={!ready}>
          {full ? '사진 올리기' : '이 부분만 올리기'}
        </Button>
      </div>
    </dialog>
  )
}
