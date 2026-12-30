// frontend/src/components/chat/Todak.tsx
// 손 흔드는 입체 토닥 (12/30 지연). 손만 몸 위에 따로 얹고 손목을 중심으로 돌림. 크기는 쓰는 곳에서 정함
//  - often : 8초마다 1.5초쯤 흔들고 쉼 (떠 있는 버튼) / once : 처음 한 번만 (챗봇 첫 화면)
//  - 동작 줄이기를 켠 사람에게는 안 움직임 (chat.css)
export default function Todak({ width, wave }: { width?: number; wave: 'often' | 'once' }) {
  return (
    <span className={`todak todak--${wave}`} style={width ? { width } : undefined} aria-hidden="true">
      <img src="/todak-body.webp" alt="" />
      <img className="todak__arm" src="/todak-arm.webp" alt="" />
    </span>
  )
}
