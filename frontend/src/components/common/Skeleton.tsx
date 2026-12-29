// frontend/src/components/common/Skeleton.tsx
// 불러오는 동안 글자 대신 회색 줄로 자리를 잡아 둠 (12/17 멘토 피드백). 화면 낭독기엔 label을 읽어 줌
// lines : 줄마다 폭(%). 카드 실제 모양과 비슷하게 넘김

import './common.css'

// card : 카드 바탕까지 그림 (카드가 아직 없는 목록 자리). 이미 카드 안이면 빼기
export default function Skeleton({ label, lines = [60, 90, 75], card = false }: { label: string; lines?: number[]; card?: boolean }) {
  return (
    <div className={`ui-skeleton${card ? ' ui-skeleton--card' : ''}`} role="status">
      <span className="ui-visually-hidden">{label}</span>
      {lines.map((width, index) => (
        <span key={index} className="ui-skeleton__bar" style={{ width: `${width}%` }} aria-hidden="true" />
      ))}
    </div>
  )
}
