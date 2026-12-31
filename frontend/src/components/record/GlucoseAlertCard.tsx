// frontend/src/components/record/GlucoseAlertCard.tsx
// 집에서 잰 혈당이 300 이상이거나 70 미만일 때 저장 화면에 보여 주는 안내 (규칙 기반, LLM 안 씀, BloodPressureAlertCard와 같은 자리)
// 문구는 #349 성은 리뷰 그대로, 저혈당은 "삼킬 수 있으면"(#683)과 119 안내(#704 지연 리뷰)를 더함. 진단처럼 단정하지 않음
// 챗봇 기록 돌아보기 안내와 같은 문구 (app/services/record_review_rules.py). 고칠 때 두 곳을 같은 PR에서
import '../common/crisis.css'

const TEXT = {
  high: {
    title: '평소보다 많이 높은 값이에요',
    message: '공복이나 식후 2시간에 한 번 더 재 보시고, 다시 재도 높으면 진료를 받아 보세요.',
  },
  low: {
    title: '평소보다 많이 낮은 값이에요',
    message:
      '삼킬 수 있으면 주스를 반 컵 정도 마시고 15분쯤 쉰 뒤 다시 재 보세요. 다시 재도 낮거나 어지럼, 식은땀, 손 떨림 같은 증상이 있으면 진료를 받아 보세요.',
  },
}

export default function GlucoseAlertCard({ level }: { level: 'high' | 'low' }) {
  const { title, message } = TEXT[level]
  return (
    <aside className="crisis-card crisis-card--danger" role="alert" aria-labelledby="glucose-alert-title">
      <p className="crisis-card__title" id="glucose-alert-title">
        {title}
      </p>
      {level === 'low' && (
        <p className="crisis-card__message">삼키기 어려우면 음식이나 음료를 주지 말고 바로 119에 연락하세요.</p>
      )}
      <p className="crisis-card__message">{message}</p>
      {level === 'low' && (
        <a className="ui-btn ui-btn--secondary crisis-card__call" href="tel:119">
          119에 전화하기
        </a>
      )}
    </aside>
  )
}
