// frontend/src/components/record/BloodPressureAlertCard.tsx
// 집에서 잰 혈압이 180 또는 120 이상일 때 저장 화면에 보여 주는 안내 (규칙 기반, LLM 안 씀)
// 증상이 있으면 119, 없으면 쉬었다가 다시 재고, 다시 재도 높으면 진료. 진단처럼 단정하지 않음
// 출처: 미국심장협회(AHA) Hypertensive Crisis 안내 (180/120 이상, 5분 뒤 재측정, 가슴 통증, 숨참, 힘 빠짐, 말 어눌함은 119)
// 수정 화면(api.md 6-3)이 생기면 거기서도 isSevereBloodPressure를 그대로 씀 (#291 리뷰)
import '../common/crisis.css'

export default function BloodPressureAlertCard() {
  return (
    // role="alert": 저장 뒤 동적으로 뜨는 긴급 안내라 화면 읽기에도 바로 읽히게 (CodeRabbit #291)
    <aside className="crisis-card crisis-card--danger" role="alert" aria-labelledby="bp-alert-title">
      <p className="crisis-card__title" id="bp-alert-title">
        혈압이 매우 높게 나왔어요
      </p>
      <p className="crisis-card__message">
        가슴 통증, 숨참, 한쪽 팔다리에 힘이 빠짐, 말이 어눌해짐 같은 증상이 있으면 바로 119에 연락하세요.
      </p>
      <p className="crisis-card__message">
        증상이 없다면 5분쯤 편히 앉아 쉰 뒤 다시 재 주세요. 다시 재도 180/120 이상이면 가능한 한 빨리 진료를 받아 보세요.
      </p>
      <a className="ui-btn ui-btn--secondary crisis-card__call" href="tel:119">
        119에 전화하기
      </a>
    </aside>
  )
}
