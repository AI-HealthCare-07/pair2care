import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router-dom'
import { reloadOnUpdate } from './appUpdate'
import AuthProvider from './auth/AuthProvider'
import { router } from './router'
import { listenForInstallPrompt } from './notifications/install'
import './index.css'

listenForInstallPrompt() // 설치 이벤트는 화면보다 먼저 올 수 있어서 시작하자마자 받아 둠
reloadOnUpdate(router)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {/* 로그인 상태(내 정보)를 앱 전체에 공유. 라우터보다 바깥이라 모든 화면에서 useAuth()로 꺼냄 */}
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>
  </StrictMode>,
)
