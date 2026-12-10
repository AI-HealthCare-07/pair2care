// frontend/src/components/record/GlucoseAlertCard.tsx
// 집에서 잰 혈당이 300 이상일 때 저장 화면에 보여 주는 안내 (규칙 기반, LLM 안 씀, BloodPressureAlertCard와 같은 자리)
// 문구는 #349 성은 리뷰 그대로. 진단처럼 단정하지 않음
import '../common/crisis.css'

export default function GlucoseAlertCard() {
  return (
    <aside className="crisis-card crisis-card--danger" role="alert" aria-labelledby="glucose-alert-title">
      <p className="crisis-card__title" id="glucose-alert-title">
        평소보다 많이 높은 값이에요
      </p>
      <p className="crisis-card__message">
        공복이나 식후 2시간에 한 번 더 재 보시고, 다시 재도 높으면 진료를 받아 보세요.
      </p>
    </aside>
  )
}
