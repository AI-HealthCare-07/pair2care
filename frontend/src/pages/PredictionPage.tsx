// frontend/src/pages/PredictionPage.tsx
// S-09 예측 결과 (/prediction, Figma M04·M04-b). 설문 저장 뒤 여기로 옴.
// 들어올 때마다 5-2를 부르고(설문에서 넘긴 state는 안 씀), 결과 카드마다 5-3으로 요인을 가져옴.
// 화면 상태 판단은 prediction/view.ts 한 곳에서 (일반 안내 / 예측 실패 / 결과).
//
// 1차 범위(팀장님 11/25): 질환 카드 · 관리 중 · 일반 안내 · 예측 실패.
// 12/4 범위(2차): 검진 줄(5-2 checkup_bands, 날짜도 여기서) · 대사증후군 카드 · 빠진 검진 항목 → S-07(?focus=) 링크
//   · 요인 카드 아래 "설문만으로는 알 수 없는 것" ℹ️. 12/1: 관리 중 카드·나이 범위 밖 일반 안내에도 검진 줄·대사증후군 (#203)
// S-11 PR2: 질환 카드 아래 "지난번과 비교"(같은 5-3 previous·changed_inputs, 낮아졌을 때만, prediction/compare.ts)
// 화면 개선안 M04 (12/15) : 참고값 → 요인 → 지난번과 비교(처음이면 다음 재설문 안내) → "건강 습관 챌린지 만들기" → 출처, 주의.
//   계산 방법(설문만으로는 알 수 없는 것)만 접고, 국건영 출처와 60대 안내, 의료 안내는 늘 보임. 습관 바꾸면 버튼은 아직 없음
// 초대 링크로 들어와 가입한 사람: 결과 맨 아래(홈으로 가기 위)에 "짝꿍 초대가 와 있어요" 카드 (#283 후속, auth/pendingInvite.ts)
// 예측 실패 → "다시 계산하기"(5-5): 200·409면 5-2를 다시 부르고, 503·시간 초과면 실패 화면 그대로 + 안내.
//
// 개발용: VITE_USE_MOCK=true일 때 주소 뒤에 ?mock=failed 처럼 붙이면 가짜 응답 경우가 바뀜
//         (이름 목록: api/predictions.mockScenarios.ts. 다시 계산 성공은 failed, 또 실패는 failed_again)

import { useEffect, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { listChallenges, type Challenge } from '../api/challenges'
import { listCheckups } from '../api/checkups'
import { ApiError } from '../api/client'
import type { PredictionDetail } from '../api/predictions'
import { predictionsApi } from '../api/predictionsApi'
import { challengesForResult } from '../challenges/indexLink'
import { compareCheckups, type CheckupComparison } from '../checkup/compareCheckups'
import Button from '../components/common/Button'
import MedicalNotice from '../components/common/MedicalNotice'
import { HomeIcon } from '../components/common/NavIcons'
import TopBar from '../components/common/TopBar'
import ReceivedInvites from '../components/pair/ReceivedInvites'
import { useReceivedInvites } from '../pair/useReceivedInvites'
import CheckupCompareCard from '../components/prediction/CheckupCompareCard'
import { GeneralCheckupCard } from '../components/prediction/CheckupLines'
import CompareCard from '../components/prediction/CompareCard'
import DiseaseCard from '../components/prediction/DiseaseCard'
import FactorsCard, { type FactorGroup } from '../components/prediction/FactorsCard'
import GeneralGuide from '../components/prediction/GeneralGuide'
import MetabolicCard from '../components/prediction/MetabolicCard'
import '../components/prediction/prediction.css'
import {
  CHECKUP_SAVED_NOTICE,
  FAILED_MESSAGE,
  FAILED_TITLE,
  INDEX_NAME,
  INVITE_CARD_TEXT,
  INVITE_CARD_TITLE,
  KNHANES_SOURCE_NOTICE,
  HEALTH_AGE_METHOD_NOTICE,
  METHOD_TITLE,
  NEXT_ACTION_BUTTON,
  RETRY_BUSY,
  RETRY_BUTTON,
  RETRY_FAILED_AGAIN,
  SIXTIES_NOTICE,
  SURVEY_LIMIT_NOTICE,
} from '../prediction/labels'
import { compareGroups, isFirstResult, type CompareGroup } from '../prediction/compare'
import { buildPredictionView, factorLines, retryFailureAction, showsSixtiesNotice, showsSourceNotice, type PredictionView } from '../prediction/view'
import { InfoIcon } from '../components/common/UiIcons'

type LoadState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; view: PredictionView; details: Details }

/** 5-3에서 가져오는 것: 질환별 요인(모델 행)과 지난번 비교. 검진 날짜는 5-2 checkup_bands에 있어서 따로 안 부름 */
interface Details {
  factorGroups: FactorGroup[]
  compare: CompareGroup[]
  isFirst: boolean
}

const HOME_PATH = '/home'
const CHECKUP_COMPARE_LIMIT = 50 // 옛날 검진을 넣어도 그 앞 날짜까지 닿게 (4-2 최대값)

const detailOf = (settled: PromiseSettledResult<PredictionDetail>): PredictionDetail | null =>
  settled.status === 'fulfilled' ? settled.value : null

/** 결과 카드마다 5-3을 불러 요인·지난번 비교를 가져옴. 하나가 실패해도 그 질환 것만 빠지고 화면은 그대로 */
async function loadDetails(view: PredictionView): Promise<Details> {
  if (view.kind !== 'RESULT') return { factorGroups: [], compare: [], isFirst: false }
  const resultCards = view.cards.filter((c) => c.kind === 'RESULT')
  const models = await Promise.allSettled(resultCards.map((c) => predictionsApi.getPrediction(c.model.id)))
  const details = models.map(detailOf)
  const factorGroups = resultCards.map((card, i) => {
    const detail = details[i]
    return { disease: card.disease, lines: detail?.method === 'MODEL' ? factorLines(detail.factors, detail.model_version) : [] }
  })
  return { factorGroups, compare: compareGroups(resultCards, details), isFirst: isFirstResult(details) }
}

export default function PredictionPage() {
  const navigate = useNavigate()
  const savedState = (useLocation().state as { savedCheckupOn?: unknown } | null)?.savedCheckupOn
  const savedCheckupOn = typeof savedState === 'string' ? savedState : null // S-07에서 저장하고 온 검진 날짜
  const [searchParams] = useSearchParams()
  const mockScenario = searchParams.get('mock')
  const [state, setState] = useState<LoadState>({ status: 'loading' })
  const [challenges, setChallenges] = useState<Challenge[]>([])
  const [reloadKey, setReloadKey] = useState(0)
  const [retrying, setRetrying] = useState(false)
  const [retryError, setRetryError] = useState<string | null>(null)
  const [checkupComparison, setCheckupComparison] = useState<CheckupComparison | null>(null)

  // effect 안에서는 Promise 콜백에서만 setState (react-hooks/set-state-in-effect, MealsPage와 같은 방식)
  useEffect(() => {
    let ignore = false
    predictionsApi
      .setMockScenario(mockScenario)
      .then(() => predictionsApi.getLatestPredictions())
      .then(async (latest) => {
        const view = buildPredictionView(latest)
        const details = await loadDetails(view)
        if (!ignore) setState({ status: 'ready', view, details })
      })
      .catch((err: unknown) => {
        if (ignore) return
        if (err instanceof ApiError && err.status === 404) {
          navigate('/onboarding', { replace: true }) // 5-2 404 = 아직 설문 기록이 없음
          return
        }
        // 401(세션 만료)은 화면에서 옮기지 않음: AuthProvider가 guest로 바뀌고 RequireAuth가 보던 화면(from)을 담아 /login으로 보냄 (#134)
        setState({ status: 'error', message: `${INDEX_NAME}를 불러오지 못했어요. 인터넷 연결을 확인하고 다시 불러와 주세요.` })
      })
    return () => {
      ignore = true
    }
  }, [mockScenario, reloadKey, navigate])

  // 지난 검진과 비교 : 검진을 저장하고 왔을 때만. 못 불러오면 카드만 빠지고 결과는 그대로
  useEffect(() => {
    if (!savedCheckupOn) return
    let ignore = false
    listCheckups(CHECKUP_COMPARE_LIMIT).then(
      (records) => {
        if (!ignore) setCheckupComparison(compareCheckups(records, savedCheckupOn))
      },
      () => undefined,
    )
    return () => {
      ignore = true
    }
  }, [savedCheckupOn])

  // "그동안 한 챌린지"용. 보조 정보라 따로 부르고, 실패하면 그 줄만 뺌
  useEffect(() => {
    const controller = new AbortController()
    listChallenges(controller.signal).then(
      (items) => {
        if (!controller.signal.aborted) setChallenges(items)
      },
      () => undefined,
    )
    return () => controller.abort()
  }, [])

  function reload() {
    setState({ status: 'loading' })
    setRetryError(null)
    setReloadKey((k) => k + 1)
  }

  // 5-5 다시 계산. 요청 중에는 버튼을 막음 (동시에 두 번 보내면 둘 다 저장될 수 있음, api.md 5-5)
  async function retry() {
    if (retrying) return
    setRetrying(true)
    setRetryError(null)
    try {
      await predictionsApi.retryPredictions()
      reload()
    } catch (err) {
      switch (retryFailureAction(err)) {
        case 'RELOAD':
          reload() // 409: 이미 계산돼 있음 → 결과를 다시 불러옴
          break
        case 'ONBOARDING':
          navigate('/onboarding', { replace: true })
          break
        case 'STAY_FAILED':
          setRetryError(RETRY_FAILED_AGAIN)
          break
      }
    } finally {
      setRetrying(false)
    }
  }

  const goHome = () => navigate(HOME_PATH)
  const invites = useReceivedInvites()
  const isGeneral = state.status === 'ready' && state.view.kind === 'GENERAL'
  // 결과를 먼저 보여 주고, 다음 할 일로 초대를 이어 줌 (설문 뒤 바로 초대로 보내면 #255 가드와 목적지가 갈라짐, 12/7 결정)
  // 결과 맨 아래라 위험도 보는 데 방해가 안 돼서, 홈에 다녀와도 초대 화면을 열 때까지 남김 (성은 님, 12/7)
  const inviteCard = invites.length > 0 && (
    <section className="pred-card pred-invite" aria-labelledby="pred-invite-title">
      <h3 className="pred-card__name" id="pred-invite-title">
        {INVITE_CARD_TITLE}
      </h3>
      <p className="pred-invite__text">{INVITE_CARD_TEXT}</p>
      <ReceivedInvites links={invites} />
    </section>
  )
  const checkedOn = state.status === 'ready' && state.view.kind === 'RESULT' ? state.view.checkedOn : null

  return (
    <div className="pred-screen">
      {/* 처음 쓰는 사람은 ‹가 홈으로 간다는 걸 모름 → 화살표 대신 오른쪽 위 집 아이콘 + 내용 끝 "홈으로 가기" (12/4 운영 확인) */}
      <TopBar
        title={isGeneral ? '건강 안내' : `나의 ${INDEX_NAME}`}
        right={
          <button type="button" className="ui-topbar__icon" onClick={goHome} aria-label="홈으로 가기">
            <HomeIcon size={24} />
          </button>
        }
      />
      <main className="pred-body">
        {predictionsApi.isMock && (
          <p className="pred-dev">가짜 데이터 ({mockScenario ?? 'normal'}), 주소 뒤 ?mock=이름 으로 바꿀 수 있어요</p>
        )}

        {state.status === 'loading' && (
          <p className="pred-status" role="status">
            {INDEX_NAME}를 불러오고 있어요.
          </p>
        )}

        {state.status === 'error' && (
          <>
            <p className="pred-error" role="alert">
              {state.message}
            </p>
            <div className="pred-actions">
              <Button variant="secondary" fullWidth onClick={reload}>
                다시 불러오기
              </Button>
              <Button variant="secondary" fullWidth onClick={goHome}>
                홈으로 가기
              </Button>
            </div>
          </>
        )}

        {state.status === 'ready' && state.view.kind === 'GENERAL' && (
          <>
            <h2 className="pred-title">{`지금은 ${INDEX_NAME} 대신\n일반 건강 안내를 보여 드려요`}</h2>
            {state.view.checkup && <GeneralCheckupCard checkup={state.view.checkup} />}
            {state.view.metabolic && <MetabolicCard metabolic={state.view.metabolic} />}
            <GeneralGuide reason={state.view.reason} isDiagnosed={state.view.isDiagnosed} />
            <MedicalNotice />
            {inviteCard}
            <div className="pred-actions">
              <Button fullWidth onClick={goHome}>
                홈으로 가기
              </Button>
            </div>
          </>
        )}

        {state.status === 'ready' && state.view.kind === 'FAILED' && (
          <>
            <h2 className="pred-title">{FAILED_TITLE}</h2>
            <p className="pred-status">{FAILED_MESSAGE}</p>
            <MedicalNotice />
            {inviteCard}
            <div className="pred-actions">
              {retryError && (
                <p className="pred-error" role="alert">
                  {retryError}
                </p>
              )}
              <Button fullWidth loading={retrying} onClick={() => void retry()}>
                {retrying ? RETRY_BUSY : RETRY_BUTTON}
              </Button>
              <Button variant="secondary" fullWidth onClick={goHome}>
                홈으로 가기
              </Button>
            </div>
          </>
        )}

        {state.status === 'ready' && state.view.kind === 'RESULT' && (
          <>
            <h2 className="pred-title">{'지금 생활습관을 기준으로\n계산한 참고값이에요'}</h2>
            {savedCheckupOn && (
              <p className="pred-info pred-info--page" role="status">
                <InfoIcon className="pred-info__icon" size={18} />
                <span>{CHECKUP_SAVED_NOTICE}</span>
              </p>
            )}
            {checkupComparison && <CheckupCompareCard comparison={checkupComparison} />}
            {state.view.cards.map((card) => (
              <DiseaseCard key={card.disease} card={card} checkedOn={checkedOn} />
            ))}
            {state.view.metabolic && <MetabolicCard metabolic={state.view.metabolic} />}
            <FactorsCard groups={state.details.factorGroups} />
            <CompareCard groups={state.details.compare} isFirst={state.details.isFirst} challenges={challengesForResult(state.view, challenges)} />
            <div className="pred-next">
              <Button variant="secondary" fullWidth onClick={() => navigate('/challenges/new')}>
                {NEXT_ACTION_BUTTON}
              </Button>
            </div>
            {showsSourceNotice(state.view) && (
              <p className="pred-info pred-info--page">
                <InfoIcon className="pred-info__icon" size={18} />
                <span>{KNHANES_SOURCE_NOTICE}</span>
              </p>
            )}
            {showsSixtiesNotice(state.view) && (
              <p className="pred-info pred-info--page">
                <InfoIcon className="pred-info__icon" size={18} />
                <span>{SIXTIES_NOTICE}</span>
              </p>
            )}
            <details className="pred-method">
              <summary>{METHOD_TITLE}</summary>
              <p className="pred-info">
                <InfoIcon className="pred-info__icon" size={18} />
                <span>{SURVEY_LIMIT_NOTICE}</span>
              </p>
              <p className="pred-info">
                <InfoIcon className="pred-info__icon" size={18} />
                <span>{HEALTH_AGE_METHOD_NOTICE}</span>
              </p>
            </details>
            <MedicalNotice />
            {inviteCard}
            <div className="pred-actions">
              <Button fullWidth onClick={goHome}>
                홈으로 가기
              </Button>
            </div>
          </>
        )}
      </main>
    </div>
  )
}
