// frontend/src/components/common/HomeScreenGuide.tsx
// C-03 홈 화면 추가 안내 (Figma 131:698). 아이폰에서 알림 켜기를 눌렀는데 홈 화면 앱이 아닐 때

import Button from './Button'

export default function HomeScreenGuide({ onClose }: { onClose: () => void }) {
  return (
    <div className="home-screen-guide" role="status">
      <p className="home-screen-guide__title">알림을 받으려면 홈 화면에 추가해 주세요</p>
      <ol className="home-screen-guide__steps">
        <li>사파리 아래 공유 버튼 누르기</li>
        <li>"홈 화면에 추가" 고르기</li>
        <li>홈 화면의 Pair n Care로 열고 알림 켜기</li>
      </ol>
      <Button variant="secondary" fullWidth onClick={onClose}>
        알겠어요
      </Button>
    </div>
  )
}
