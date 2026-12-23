// 목록 아래 상태 : 오류와 다시 시도, 불러오는 중, 더 보기
import Button from '../common/Button'

interface Props {
  error: string | null
  isLoading: boolean
  hasMore: boolean
  onMore: () => void
  /** 첫 쪽을 못 받았을 때. 더 보기가 실패하면 더 보기를 다시 누르면 됨 */
  onRetry: () => void
}

export default function ListStatus({ error, isLoading, hasMore, onMore, onRetry }: Props) {
  return (
    <>
      {error && (
        <p className="meal-status meal-status--error" role="alert">
          {error}
        </p>
      )}
      {isLoading && (
        <p className="meal-status" role="status">
          불러오고 있어요.
        </p>
      )}
      {!isLoading && (hasMore || error) && (
        <Button variant="secondary" fullWidth className="admin-page__more" onClick={hasMore ? onMore : onRetry}>
          {hasMore ? '더 보기' : '다시 시도'}
        </Button>
      )}
    </>
  )
}
