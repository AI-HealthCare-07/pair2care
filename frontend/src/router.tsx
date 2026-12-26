import { createBrowserRouter, Outlet, ScrollRestoration } from 'react-router-dom'
import RecordsLayout from './layouts/RecordsLayout'
import TabLayout from './layouts/TabLayout'
import StartPage from './pages/StartPage'
import ChatPage from './pages/ChatPage'
import SignupPage from './pages/SignupPage'
import LoginPage from './pages/LoginPage'
import PasswordResetPage from './pages/PasswordResetPage'
import PasswordChangePage from './pages/PasswordChangePage'
import SurveyPage from './pages/SurveyPage'
import WeeklyRecordPage from './pages/WeeklyRecordPage'
import PredictionPage from './pages/PredictionPage'
import CheckupPage from './pages/CheckupPage'
import GamesPage from './pages/GamesPage'
import GardenPage from './pages/GardenPage'
import HomePage from './pages/HomePage'
import ChallengesPage from './pages/ChallengesPage'
import ChallengeCreatePage from './pages/ChallengeCreatePage'
import ChallengeDetailPage from './pages/ChallengeDetailPage'
import PastChallengesPage from './pages/PastChallengesPage'
import PairsPage from './pages/PairsPage'
import InvitePage from './pages/InvitePage'
import RecordsPage from './pages/RecordsPage'
import RecordFormPage from './pages/RecordFormPage'
import MealsPage from './pages/MealsPage'
import MealPickPage from './pages/MealPickPage'
import MealResultPage from './pages/MealResultPage'
import MyPage from './pages/MyPage'
import NotFoundPage from './pages/NotFoundPage'
import ErrorPage from './pages/ErrorPage'
import TermsPage from './pages/TermsPage'
import AdminHomePage from './pages/AdminHomePage'
import AdminUsagePage from './pages/AdminUsagePage'
import AdminManagersPage from './pages/AdminManagersPage'
import AdminMealsPage from './pages/AdminMealsPage'
import AdminMembersPage from './pages/AdminMembersPage'
import AdminDeletionsPage from './pages/AdminDeletionsPage'
import AdminFoodsPage from './pages/AdminFoodsPage'
import RequireAuth from './auth/RequireAuth'
import GuestOnly from './auth/GuestOnly'


export const router = createBrowserRouter([
  {
    // 화면을 옮기면 맨 위부터 보여 줌 (뒤로 가기는 보던 위치로). 없으면 긴 화면 아래에서 누른 버튼의 스크롤이
    // 다음 화면에 남아, 짧은 화면은 위쪽이 헤더 뒤로 잘려 보였음 (12/8 챌린지 시작하기 → 상세)
    element: (
      <>
        <ScrollRestoration />
        <Outlet />
      </>
    ),
    errorElement: <ErrorPage />, // 어느 화면이든 그리다 오류가 나면
    children: [
      {
        element: <GuestOnly />,                           // 이미 로그인했으면 홈(설문 전이면 설문)으로
        children: [
          { path: '/', element: <StartPage /> },
          { path: '/signup', element: <SignupPage /> },
          { path: '/login', element: <LoginPage /> },
          { path: '/password-reset', element: <PasswordResetPage /> },   // S-05 비밀번호 찾기 (api.md 2-7)
        ],
      },
      {
        element: <RequireAuth />,                         // 아래 children은 로그인해야 들어감
        children: [
          { path: '/onboarding', element: <SurveyPage /> },   // S-06 가입 설문 (설문 전이면 가드가 여기로 보냄)
          { path: '/survey/edit', element: <SurveyPage kind="EDIT" /> },   // 마이에서 설문 고치기 (api.md 3-4, 하단 탭 없음)
          { path: '/survey/weekly', element: <SurveyPage kind="WEEKLY" /> },   // S-11 주간 재설문 (기록 탭 카드에서, 하단 탭 없음)
          { path: '/survey/weekly/records', element: <WeeklyRecordPage /> },   // S-11 뒷부분 주간 기록 6종 → S-09
          { path: '/prediction', element: <PredictionPage /> },   // S-09 예측 결과 (설문 저장 뒤, 하단 탭 없음)
          { path: '/my/password', element: <PasswordChangePage /> },   // 비밀번호 변경 (마이에서, api.md 2-5, 하단 탭 없음)
          { path: '/checkup', element: <CheckupPage /> },   // S-07 검진 수치 입력 (?focus=칸 이름, 하단 탭 없음)
          { path: '/challenges/new', element: <ChallengeCreatePage /> },   // S-14 챌린지 만들기 (M06, 하단 탭 없음)
          { path: '/garden', element: <GardenPage /> },
          { path: '/games/:gameId?', element: <GamesPage /> },   // S-28 미니게임 (홈에서 들어감, 하단 탭 없음)
          { path: '/chat', element: <ChatPage /> },   // 챗봇 토닥 (탭 화면 오른쪽 아래 버튼에서, 하단 탭 없음, 12/11)
          { path: '/invite/:code', element: <InvitePage /> },   // S-16 초대 링크를 연 사람 (M17, 하단 탭 없음, 로그인 뒤 돌아옴)
          { path: '/invite/received/:pairId', element: <InvitePage /> },   // S-16 내 계정에 연결된 초대 (홈, S-09 카드에서, api.md 8-4d, 8-5b)
          { path: '/invite', element: <InvitePage /> },   // S-16 초대 메일의 링크 /invite#t=토큰 (api.md 8-3b, 8-4b)
          { element: <TabLayout />,
            children: [
              { path: '/home', element: <HomePage /> },
              { path: '/challenges', element: <ChallengesPage /> },
              { path: '/challenges/past', element: <PastChallengesPage /> },   // 지난 챌린지 모두 보기 (S-13에서, 12/11)
              { path: '/challenges/:id', element: <ChallengeDetailPage /> },
              { path: '/pairs', element: <PairsPage /> },
              { element: <RecordsLayout />,   // 위 카드와 탭 줄은 그대로 두고 내용만 바꿈
                children: [
                  { path: '/records', element: <RecordsPage /> },
                  { path: '/records/:kind', element: <RecordsPage /> },        // S-19 항목별 탭 (식단은 아래 /records/meals가 먼저 잡음)
                  { path: '/records/meals', element: <MealsPage /> },
                ],
              },
              { path: '/my', element: <MyPage /> },
            ],
          },
          { path: '/records/meals/:id', element: <MealPickPage /> },
          { path: '/records/meals/:id/result', element: <MealResultPage /> },   // S-23 영양 결과 (M11, 하단 탭 없음)
          { path: '/records/:kind/new', element: <RecordFormPage /> },   // 기록 입력 (M07-c, 하단 탭 없음)
          { path: '/records/:kind/edit', element: <RecordFormPage isEdit /> },   // 기록 고치기, 지우기 (6-3). 고칠 기록은 목록에서 state로 받음
          { path: '/admin', element: <AdminHomePage /> },   // 백오피스 메인 (api.md 14-0, 관리자만, 일반 회원은 홈으로)
          { path: '/admin/usage', element: <AdminUsagePage /> },   // 백오피스 이용 현황 상세 (api.md 14-15, 관리자만)
          { path: '/admin/members/:id?', element: <AdminMembersPage /> },   // 백오피스 회원 현황과 상세 (api.md 14-7 ~ 14-9, 총괄만)
          { path: '/admin/managers', element: <AdminManagersPage /> },   // 백오피스 관리자 현황 (api.md 14-10, 총괄만)
          { path: '/admin/meals', element: <AdminMealsPage /> },   // 백오피스 사진 라벨링 (api.md 14장, 관리자만, 하단 탭 없음)
          { path: '/admin/deletions', element: <AdminDeletionsPage /> },   // 백오피스 계정 삭제 요청 (api.md 14-5, 14-6, 총괄만)
          { path: '/admin/foods', element: <AdminFoodsPage /> },   // 백오피스 새 음식 후보 (api.md 14-3, 14-4)
        ],
      },
      { path: '/terms/:kind', element: <TermsPage /> },   // 약관 전문 (로그인 없이도, 마이 화면 링크, 12/17)
      { path: '*', element: <NotFoundPage /> },   // 위에 없는 "모든 주소"
    ],
  },
])