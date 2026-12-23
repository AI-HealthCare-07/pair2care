// frontend/src/pages/MyPage.tsx
// S-27 마이 (Figma M18). 내 건강 정보(가입, 최근 설문 답 요약, 12/10)·건강 정보(검진 수치 입력·설문 고치기)·데이터 활용(선택 동의 켜기·끄기, 2-6)·알림(아이폰이면 C-03 홈 화면 추가 안내, 크롬이 설치 조건을 주면 앱 설치 버튼)·계정(내 정보 + 로그아웃 + 삭제 요청). 짝꿍 묶음은 화면이 생기면 붙임

import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Link } from 'react-router-dom'
import { logout } from '../api/auth'
import { clearSentInvites } from '../pair/sentInvites'
import { getLatestCheckup, type CheckupRecord } from '../api/checkups'
import { ApiError } from '../api/client'
import { getConsents, saveConsent } from '../api/consents'
import type { HealthProfile } from '../api/healthProfiles'
import { healthProfilesApi } from '../api/healthProfilesApi'
import { termsPath } from '../auth/termsRoute'
import { TERMS_TEXT } from '../auth/termsText'
import { useAuth } from '../auth/useAuth'
import { ShieldIcon } from '../components/common/Icons'
import AccountDeletionRequest from '../components/common/AccountDeletionRequest'
import Button from '../components/common/Button'
import HomeScreenGuide from '../components/common/HomeScreenGuide'
import Switch from '../components/common/Switch'
import { checkupValueTexts } from '../checkup/checkupFields'
import { needsHomeScreenHere, needsSafariFirst } from '../notifications/homeScreen'
import { currentSubscription, disablePush, enablePush, isPushSupported, pushState } from '../notifications/push'
import ReminderSetting from '../notifications/ReminderSetting'
import { canInstall, promptInstall, subscribeInstall } from '../notifications/install'
import { profileAnswers, profileSummary } from '../survey/profileSummary'
import '../components/home/home.css'

type PushNotice = 'guide' | 'unsupported' | 'denied' | 'enabled' | 'disabled' | 'error'

const PUSH_NOTICE_TEXT: Record<Exclude<PushNotice, 'guide'>, string> = {
  unsupported: '이 브라우저에서는 알림을 받을 수 없어요. 크롬이나 사파리로 열어 주세요.',
  denied: '알림이 막혀 있어요. 기기 설정에서 Pair\u00a0n\u00a0Care 알림을 허용한 뒤 다시 켜 주세요.',
  enabled: '알림을 켰어요. 짝꿍 소식과 챌린지 알림이 이 기기로 와요.',
  disabled: '이 기기 알림을 껐어요.',
  error: '알림 설정을 바꾸지 못했어요. 잠시 뒤 다시 시도해 주세요.',
}

export default function MyPage() {
  const { state, clear } = useAuth()
  const [loggingOut, setLoggingOut] = useState(false)
  const me = state.status === 'authed' ? state.me : null
  const [modelImprovement, setModelImprovement] = useState<boolean | null>(null) // null = 불러오는 중·실패
  const [consentSaving, setConsentSaving] = useState(false)
  const [consentError, setConsentError] = useState<string | null>(null)
  const [consentSaved, setConsentSaved] = useState<boolean | null>(null) // 방금 저장한 값 (켬·끔 확인 문구용, 다시 누르면 지움)
  const [pushNotice, setPushNotice] = useState<PushNotice | null>(null)
  const [isPushOn, setIsPushOn] = useState(false) // 이 기기에서 알림을 받고 있으면 켬
  const [pushBusy, setPushBusy] = useState(false)
  const pushSwitchRef = useRef<HTMLInputElement>(null) // 안내를 닫으면 포커스를 이 토글로 돌려줌 (#184 리뷰)
  const installable = useSyncExternalStore(subscribeInstall, canInstall) // 크롬이 설치 조건을 줬을 때만 true
  const [profile, setProfile] = useState<HealthProfile | null>(null)
  const [profileError, setProfileError] = useState<string | null>(null)
  const [isAllOpen, setIsAllOpen] = useState(false)
  const [checkup, setCheckup] = useState<CheckupRecord | null>(null) // 최근 검진 (없거나 못 불러오면 줄을 안 보임)
  const summary = profile ? profileSummary(profile) : null

  // 이 기기에서 알림을 받고 있으면 토글을 켬으로, 기기에서 막았으면 안내까지. 기기 설정에 다녀와도 다시 봄
  useEffect(() => {
    let alive = true
    function refresh() {
      if (document.visibilityState !== 'visible') return
      pushState()
        .then((state) => {
          if (!alive) return
          setIsPushOn(state === 'on')
          setPushNotice((prev) => (state === 'blocked' ? 'denied' : prev === 'denied' ? null : prev))
        })
        .catch(() => {})
    }
    refresh()
    document.addEventListener('visibilitychange', refresh)
    return () => {
      alive = false
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [])

  // 최근 설문(3-2) : 가입이나 고치기, 재설문 때 뭐라고 답했는지 보여 줌. 화면에만 두고 로그에 남기지 않음
  useEffect(() => {
    let alive = true
    healthProfilesApi
      .getLatestHealthProfile()
      .then((latest) => {
        if (alive) setProfile(latest)
      })
      .catch((err) => {
        if (!alive) return
        // 404는 설문이 아직 없는 것이라 다시 열어도 같음 (현지 리뷰)
        const isEmpty = err instanceof ApiError && err.status === 404
        setProfileError(isEmpty ? '아직 설문 답이 없어요.' : '설문 답을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.')
      })
    // 최근 검진(4-2) : 위험도에도 쓰이는 값이라 같이 보여 줌. 실패하면 줄만 빼고 조용히 넘어감 (아래 검진 카드에서 입력 가능)
    getLatestCheckup()
      .then((latest) => {
        if (alive) setCheckup(latest)
      })
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [])

  useEffect(() => {
    let alive = true
    getConsents()
      .then((items) => {
        if (alive) setModelImprovement(items.find((i) => i.agreement === 'MODEL_IMPROVEMENT')?.is_agreed ?? false)
      })
      .catch(() => {
        if (alive) setConsentError('동의 상태를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.')
      })
    return () => {
      alive = false
    }
  }, [])

  async function toggleModelImprovement() {
    if (modelImprovement === null) return
    const next = !modelImprovement
    setConsentSaving(true)
    setConsentError(null)
    setConsentSaved(null)
    try {
      const saved = await saveConsent('MODEL_IMPROVEMENT', next)
      setModelImprovement(saved.is_agreed)
      setConsentSaved(saved.is_agreed)
    } catch (err) {
      setConsentError(err instanceof ApiError ? err.message : '저장하지 못했어요. 다시 시도해 주세요.')
    } finally {
      setConsentSaving(false)
    }
  }

  async function handlePushChange() {
    if (needsHomeScreenHere()) return setPushNotice('guide') // 아이폰 사파리 탭은 홈 화면 앱에서만 받음 (C-03)
    if (!isPushSupported()) return setPushNotice('unsupported')
    setPushBusy(true)
    try {
      if (isPushOn) {
        await disablePush()
        setIsPushOn(false)
        setPushNotice('disabled')
      } else if ((await enablePush()) === 'enabled') {
        setIsPushOn(true)
        setPushNotice('enabled')
      } else {
        setPushNotice('denied')
      }
    } catch {
      setPushNotice('error')
    } finally {
      setPushBusy(false)
    }
  }

  async function handleLogout() {
    setLoggingOut(true)
    // 로그아웃하면 이 기기로 알림이 안 가게 구독도 끊음 (2-4). 다음 사람이 이 기기로 로그인해도 앞 사람 알림이 안 옴
    const subscription = await currentSubscription().catch(() => null)
    try {
      await logout(subscription?.endpoint) // 서버가 refresh 쿠키와 이 기기 구독을 지움 (2-4, 로그인 없이도 204)
    } catch {
      // 서버가 안 받아도 이 기기에서는 로그아웃 (메모리 토큰은 logout()이 비움)
    } finally {
      await subscription?.unsubscribe().catch(() => false)
      clearSentInvites() // 이 기기에 적어 둔 초대 받는 사람 이메일
      clear() // 가드가 /login으로 보냄 (직접 로그아웃이라 "로그인 뒤 돌아올 주소"는 안 붙음)
    }
  }

  return (
    <section className="home-page" aria-labelledby="my-title">
      <div className="my-header">
        <h1 id="my-title" className="home-header__title">
          마이
        </h1>
        {me?.admin_role && (
          // 관리자만 보임 (api.md 2-5 admin_role). 막는 건 서버(14장 403)라 입구만 숨김
          <Link className="my-header__admin" to="/admin" aria-label="백오피스" title="백오피스">
            <ShieldIcon size={30} />
          </Link>
        )}
      </div>
      <section className="home-card" aria-labelledby="my-profile-title">
        <div className="my-profile__head">
          <h2 id="my-profile-title" className="home-section-title">
            내 건강 정보
          </h2>
          {profile && <p className="home-muted">{answeredOn(profile.created_at)} 응답 기준</p>}
        </div>
        {!profile && !profileError && <p className="home-muted" role="status">설문 답을 불러오고 있어요.</p>}
        {profileError && (
          <p className="ui-field__note is-error" role="alert">
            {profileError}
          </p>
        )}
        {summary && (
          <>
            <ul className="my-profile__tiles" aria-label="키, 몸무게, BMI">
              <li>
                <small>키</small>
                <strong>{summary.height}</strong>
              </li>
              <li>
                <small>몸무게</small>
                <strong>{summary.weight}</strong>
              </li>
              <li>
                <small>BMI</small>
                <strong>{summary.bmi ?? '없음'}</strong>
              </li>
            </ul>
            <dl className="my-profile__facts">
              <div>
                <dt>진단받은 병</dt>
                <dd className={summary.diagnosed.length ? 'is-on' : undefined}>{summary.diagnosed.join(', ') || '없음'}</dd>
              </div>
              <div>
                <dt>가족력</dt>
                <dd>{summary.family.join(', ') || '없음'}</dd>
              </div>
              <div>
                <dt>흡연</dt>
                <dd>{summary.smoking}</dd>
              </div>
              <div>
                <dt>음주</dt>
                <dd>{summary.drinking}</dd>
              </div>
              {checkup && (
                <div className="my-profile__checkup">
                  <dt>
                    최근 검진
                    <small>{answeredOn(checkup.checked_on)}</small>
                  </dt>
                  <dd>
                    {checkupValueTexts(checkup).map((value) => (
                      <span key={value}>{value}</span>
                    ))}
                  </dd>
                </div>
              )}
            </dl>
            <button
              type="button"
              className="my-profile__toggle"
              aria-expanded={isAllOpen}
              aria-controls="my-profile-all"
              onClick={() => setIsAllOpen((open) => !open)}
            >
              {isAllOpen ? '설문 답변 접기' : '설문 답변 보기'}
            </button>
            {isAllOpen && profile && (
              <div id="my-profile-all" className="my-profile__all">
                {profileAnswers(profile, me?.gender ?? null).map((group) => (
                  <section key={group.title} aria-label={group.title}>
                    <h3>{group.title}</h3>
                    <dl>
                      {group.rows.map((row) => (
                        <div key={row.name}>
                          <dt>{row.name}</dt>
                          <dd>{row.value}</dd>
                        </div>
                      ))}
                    </dl>
                  </section>
                ))}
              </div>
            )}
          </>
        )}
        <Link className="my-profile__edit" to="/survey/edit">
          건강 설문 수정
        </Link>
      </section>
      <section className="home-card" aria-labelledby="my-health-title">
        <h2 id="my-health-title" className="home-section-title">
          검진 수치
        </h2>
        <p className="home-muted">검진 결과를 넣으면 수치로도 확인할 수 있어요.</p>
        <Link className="ui-btn ui-btn--secondary" to="/checkup">
          검진 수치 입력하기
        </Link>
      </section>
      <section className="home-card" aria-labelledby="my-notify-title">
        <h2 id="my-notify-title" className="home-section-title">
          알림
        </h2>
        <p className="home-muted">앱을 닫아 두어도 챌린지와 짝꿍 소식을 알려 드려요.</p>
        {/* 권한을 거절했거나 홈 화면 앱이 아니면 켜지지 않고 아래에 이유를 보여 줌 (checked는 실제 상태만 따름) */}
        <Switch ref={pushSwitchRef} checked={isPushOn} disabled={pushBusy} onChange={() => void handlePushChange()}>
          알림 받기
        </Switch>
        {pushNotice === 'guide' && (
          <HomeScreenGuide
            openInSafariFirst={needsSafariFirst(navigator.userAgent)}
            onClose={() => {
              setPushNotice(null)
              pushSwitchRef.current?.focus()
            }}
          />
        )}
        <p className="home-muted home-live" role="status">
          {pushNotice && pushNotice !== 'guide' ? PUSH_NOTICE_TEXT[pushNotice] : ''}
        </p>
        {isPushOn && <ReminderSetting />}
        {installable && (
          <>
            <p className="home-muted">홈 화면에 앱으로 설치하면 바로 열 수 있어요.</p>
            <Button variant="secondary" onClick={() => void promptInstall()}>
              홈 화면에 앱 설치
            </Button>
          </>
        )}
      </section>
      <section className="home-card" aria-labelledby="my-data-title">
        <h2 id="my-data-title" className="home-section-title">
          데이터 활용
        </h2>
        <Switch
          checked={modelImprovement === true}
          disabled={modelImprovement === null || consentSaving}
          onChange={() => void toggleModelImprovement()}
        >
          예측 모델과 식단 사진 분류 개선에 내 데이터 활용
        </Switch>
        <p className="home-muted">
          동의한 뒤의 설문, 검진, 식단 사진만 이름 없이 학습에 사용해요. 끄면 다음 학습부터 사용하지 않아요.
        </p>
        {/* status 문단은 항상 두고 글자만 바꿈: 문단이 글자와 같이 새로 생기면 VoiceOver가 안 읽을 때가 있음 (#193 현지 리뷰) */}
        <p className="home-muted home-live" role="status">
          {consentSaved === null ? '' : `✓ ${consentSaved ? '저장했어요. 이제부터 학습에 사용해요.' : '저장했어요. 다음 학습부터 사용하지 않아요.'}`}
        </p>
        {consentError && (
          <p className="ui-field__note is-error" role="alert">
            {consentError}
          </p>
        )}
      </section>
      {/* 가입 때 동의한 약관 전문을 다시 보기 (12/17) */}
      <section className="home-card" aria-labelledby="my-terms-title">
        <h2 id="my-terms-title" className="home-section-title">
          약관
        </h2>
        <ul className="my-terms">
          {(['TERMS', 'PRIVACY', 'SENSITIVE_HEALTH', 'MODEL_IMPROVEMENT'] as const).map((agreement) => (
            <li key={agreement}>
              <Link to={termsPath(agreement)}>
                {TERMS_TEXT[agreement].title}
                {/* 꺽쇠 모양은 기록 탭 힌트 버튼(RecordTabs)과 같음 */}
                <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
                  <path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </Link>
            </li>
          ))}
        </ul>
      </section>
      <section className="home-card" aria-labelledby="my-account-title">
        <h2 id="my-account-title" className="home-section-title">
          계정
        </h2>
        {me && (
          <p>
            <strong>{me.nickname}</strong>
            <br />
            <span className="home-muted">{me.email}</span>
          </p>
        )}
        <Link className="my-profile__edit" to="/my/password">
          비밀번호 변경
        </Link>
        <Button variant="secondary" loading={loggingOut} onClick={() => void handleLogout()}>
          {loggingOut ? '로그아웃하고 있어요' : '로그아웃'}
        </Button>
        <AccountDeletionRequest />
      </section>
    </section>
  )
}

/** "12월 10일", 올해가 아니면 "2025년 5월 10일" (서울 기준) */
function answeredOn(iso: string): string {
  const date = new Date(iso)
  const year = (d: Date) => new Intl.DateTimeFormat('ko-KR', { year: 'numeric', timeZone: 'Asia/Seoul' }).format(d)
  const withYear = year(date) !== year(new Date())
  return new Intl.DateTimeFormat('ko-KR', {
    ...(withYear ? { year: 'numeric' } : {}),
    month: 'long',
    day: 'numeric',
    timeZone: 'Asia/Seoul',
  }).format(date)
}
