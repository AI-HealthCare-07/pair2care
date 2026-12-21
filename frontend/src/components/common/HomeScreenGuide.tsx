// frontend/src/components/common/HomeScreenGuide.tsx
// C-03 홈 화면 추가 안내 (Figma 131:698). 아이폰에서 알림 받기를 켰는데 홈 화면 앱이 아닐 때

import Button from './Button'

interface Props {
  openInSafariFirst: boolean // 카톡 등 사파리가 아닌 브라우저면 첫 단계가 "사파리로 열기"
  onClose: () => void
}

export default function HomeScreenGuide({ openInSafariFirst, onClose }: Props) {
  return (
    <div className="home-screen-guide" role="status">
      <p className="home-screen-guide__title">알림을 받으려면 홈 화면에 추가해 주세요</p>
      <p className="home-screen-guide__why">{'아이폰은 홈 화면에 추가한 앱에서만 웹\u00a0알림을 받을 수 있어요.'}</p>
      <ol className="home-screen-guide__steps">
        {openInSafariFirst && <li>메뉴에서 "Safari로 열기" 누르기</li>}
        {/* 공유 버튼 위치는 iOS 버전·탭 막대 설정마다 달라서 "아래" 같은 위치는 안 씀 (#184 리뷰) */}
        <li>
          사파리의 공유 버튼(□↑) 누르기
          {/* 화면을 내리면 사파리가 도구 막대를 숨겨서 공유 버튼이 안 보임 (12/18 지연 아이폰 확인) */}
          <span className="home-screen-guide__hint">안 보이면 화면을 살짝 끌어내려 주세요</span>
        </li>
        <li>
          "홈 화면에 추가" 고르기
          {/* iOS 버전에 따라 공유 창 첫 목록에 없고 "더 보기" 안에 있음 (12/18 지연 아이폰 확인) */}
          <span className="home-screen-guide__hint">목록에 없으면 "더 보기"를 눌러 찾아 주세요</span>
        </li>
        <li>홈 화면의 Pair n Care로 열고 '알림 받기' 켜기</li>
      </ol>
      <Button variant="secondary" fullWidth onClick={onClose}>
        알겠어요
      </Button>
    </div>
  )
}
