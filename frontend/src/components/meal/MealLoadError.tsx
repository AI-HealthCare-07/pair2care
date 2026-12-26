// 식단을 못 불러왔을 때. 글만 두면 막다른 화면이라 다시 시도와 목록으로 가기를 같이 둠 (S-22, S-23)
import Button from '../common/Button'

interface Props {
  message: string | null
  onRetry?: () => void // 주소의 번호가 잘못됐으면 다시 불러도 같아서 안 줌
  onList: () => void
}

export default function MealLoadError({ message, onRetry, onList }: Props) {
  return (
    <div className="meal-load-error">
      <p className="meal-status meal-status--error" role="alert">
        {message ?? '식단을 찾을 수 없어요.'}
      </p>
      {onRetry && (
        <Button fullWidth onClick={onRetry}>
          다시 시도
        </Button>
      )}
      <Button variant="secondary" fullWidth onClick={onList}>
        식단 목록으로
      </Button>
    </div>
  )
}
