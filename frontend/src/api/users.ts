// frontend/src/api/users.ts
// 내 정보 (api.md 2-5). 인증 가드(AuthContext)가 앱 켜질 때 한 번 부름
// 토큰이 없거나 만료면 apiFetch가 refresh 쿠키로 재발급 → 다시 요청까지 알아서 함 → 그래도 안 되면 401

import { apiFetch, setAccessToken, toApiError } from './client'
import type { Gender } from './auth'

export type AdminRole = 'SUPER_ADMIN' | 'ADMIN' | 'VIEWER'

export interface Me {
  id: number
  email: string
  nickname: string
  gender: Gender
  birthday: string               // 'YYYY-MM-DD'
  region: string | null
  has_health_profile: boolean    // false면 가드가 /onboarding으로 보냄 (1단계에서 추가한 값)
  admin_role: AdminRole | null   // 백오피스 역할 (api.md 2-5). 마이의 "백오피스" 링크에만 씀, 막는 건 서버
  created_at: string
}

const useMock = import.meta.env.VITE_USE_MOCK === 'true'

// 가짜 모드(백엔드 없이 화면 볼 때)에서도 가드가 /login으로 막지 않게 고정값
const MOCK_ME: Me = {
  id: 1, email: 'demo@example.com', nickname: '데모', gender: 'MALE',
  birthday: '1980-01-01', region: null, has_health_profile: true, admin_role: 'SUPER_ADMIN', created_at: '2026-11-25T00:00:00+09:00',
}

/** 비밀번호 변경 (api.md 2-5). 현재 비밀번호가 틀리면 403. 다른 기기는 로그아웃되고 이 기기는 새 토큰으로 이어 씀 */
export async function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  if (useMock) return
  const res = await apiFetch('/users/me/password', {
    method: 'PATCH',
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  })
  if (!res.ok) throw await toApiError(res)
  setAccessToken(((await res.json()) as { access_token: string }).access_token)
}

export async function fetchMe(): Promise<Me> {
  if (useMock) return MOCK_ME
  const res = await apiFetch('/users/me')
  if (!res.ok) throw await toApiError(res) // 401이면 apiFetch가 refresh까지 시도한 뒤라 진짜 로그아웃 상태
  return (await res.json()) as Me
}

/** 2-9 계정 삭제 요청. 팀에 알림만 가고 계정은 바로 지워지지 않음. 메일을 못 보내면 503 */
export async function requestAccountDeletion(): Promise<void> {
  if (useMock) return
  const res = await apiFetch('/users/me/deletion-request', { method: 'POST' })
  if (!res.ok) throw await toApiError(res)
}
