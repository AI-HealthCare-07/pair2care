// frontend/src/components/meal/MealPhoto.tsx
// 올린 사진. 주소가 비었거나 불러오지 못하면 자리 표시(카메라 아이콘)를 보여 줌
//  - image_url은 조회마다 바뀌는 10분 서명 URL(#265) → 잘 보이는 동안은 처음 주소를 계속 씀 (mealPhotoSrc.ts)
//  - 못 불러오면(10분 지남) onExpired로 다시 조회를 부탁함. 조회 부탁은 새 주소가 잘 뜰 때까지 한 번만 (반복 조회를 막음)
//  - 사진 다시 받기는 새 주소가 올 때마다 한 번씩: 진짜 없는 사진 + 분석 대기 중이면 10초 조회마다 새 주소가 와서
//    사진 요청이 10초마다 한 번 나감. 10분 지난 주소를 되살리려면 필요해서 그대로 둠 (#267 지연 님 리뷰)

import { useRef, useState } from 'react'
import { nextPhotoState, type PhotoState } from './mealPhotoSrc'

interface Props {
  src: string
  onExpired?: () => void
  /** 분석 중이면 사진 위에 스캔선과 모서리 틀을 겹쳐 보여 줌 (장식이라 화면 읽기에서 숨김) */
  scanning?: boolean
}

export default function MealPhoto({ src, onExpired, scanning = false }: Props) {
  const [photo, setPhoto] = useState<PhotoState>({ shown: src, broken: false })
  const askedAgain = useRef(false)

  // props가 바뀐 렌더에서 바로 상태를 맞춤 (effect 안 setState 대신, React 문서의 "props 변화에 맞춰 상태 조정")
  const next = nextPhotoState(photo, src)
  if (next !== photo) setPhoto(next)

  function handleError() {
    setPhoto((prev) => ({ ...prev, broken: true }))
    if (onExpired && !askedAgain.current) {
      askedAgain.current = true
      onExpired()
    }
  }

  const isEmpty = !next.shown || next.broken
  return (
    <div className="meal-photo-frame">
      {isEmpty ? (
        <div className="meal-photo meal-photo--empty">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M4 8h3l1.5-2h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z" />
            <circle cx="12" cy="13" r="3.5" />
          </svg>
          <span>업로드한 사진</span>
        </div>
      ) : (
        <img
          className="meal-photo"
          src={next.shown}
          alt="업로드한 사진"
          onError={handleError}
          onLoad={() => {
            askedAgain.current = false
          }}
        />
      )}
      {scanning && (
        <div className="meal-scan" aria-hidden="true">
          <span className="meal-scan__corner meal-scan__corner--tl" />
          <span className="meal-scan__corner meal-scan__corner--tr" />
          <span className="meal-scan__corner meal-scan__corner--bl" />
          <span className="meal-scan__corner meal-scan__corner--br" />
          <span className="meal-scan__sweep">
            <span className="meal-scan__line" />
          </span>
        </div>
      )}
    </div>
  )
}
