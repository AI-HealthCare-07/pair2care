// 백오피스 화면의 오류 처리 (대시보드 빼고). 403이면 대시보드로 보내고 역할을 다시 읽음 (메뉴도 새 역할에 맞게).
// 화면이 사라지면서 보던 회원 정보도 같이 없어짐. 일반 회원이면 대시보드가 다시 홈으로 보냄
import { useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError } from '../../api/client'
import { MealApiError } from '../../api/meals'
import { useAuth } from '../../auth/useAuth'

/** 화면에 보여 줄 문구. 403이라 화면을 떠나면 null */
export function useAdminError() {
  const navigate = useNavigate()
  const { reload } = useAuth()
  return useCallback(
    (err: unknown, fallback: string): string | null => {
      if (!(err instanceof MealApiError || err instanceof ApiError)) return fallback
      if (err.status !== 403) return err.message
      void reload()
      navigate('/admin', { replace: true })
      return null
    },
    [navigate, reload],
  )
}
