// frontend/src/pages/SurveyPage.tsx
// S-06 가입 설문 (Figma M02) · REQ-PROF-001, PRED-004 · api.md 3-1(저장)·3-6(문항 정의)
// /survey/edit: 마이에서 설문 고치기 (api.md 3-4). 3-2 최근 설문으로 답을 미리 채우고 kind EDIT로 저장
//   한 문항씩이 아니라 한 화면 목록에서 누른 줄만 펼쳐서 고침 (12/24, components/survey/SurveyEditList.tsx)
// /survey/weekly: S-11 주간 재설문 앞부분. 3-2로 미리 채움
//   → 저장 뒤 주간 기록 6종(/survey/weekly/records) → S-09. 진입은 기록 탭 "이번 주 설문" 카드 (12/1 팀 결정)
// 한 화면에 한 문항, 진행률(남은 문항 기준 %), 이전·다음. 건너뛰기로 사람마다 문항 수가 다름.
// 흐름: 문항 정의(3-6, kind마다 서버에서) → 보일 문항 계산 → 답 → 마지막에서 3-1 저장 → 결과 화면으로 이동
//   문항을 못 불러오면 상수로 대신하지 않고 "다시 시도" (survey/loadSurvey.ts)

import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { healthProfilesApi } from '../api/healthProfilesApi'
import { ApiError } from '../api/client'
import { surveyErrorAction } from '../api/healthProfiles'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import NumberAnswer from '../components/survey/NumberAnswer'
import SurveyEditList from '../components/survey/SurveyEditList'
import OptionList from '../components/survey/OptionList'
import SurveyProgress from '../components/survey/SurveyProgress'
import { hasChanges, nextOpenField } from '../survey/editList'
import { loadSurvey, type LoadedSurvey } from '../survey/loadSurvey'
import { AUTO_ADVANCE_DELAY_MS, autoAdvanceTarget } from '../survey/autoAdvance'
import { firstQuestion, nextQuestion, previousQuestion, progressPercent } from '../survey/navigation'
import { answersFromProfile, buildSurveyRequest, validateAnswers, weeklyAnswersFromProfile } from '../survey/payload'
import type { AnswerValue, Gender, SurveyAnswers, SurveyDefinition } from '../survey/types'
import { useGender } from '../survey/useGender'
import { WEEKLY_RECORDS_PATH } from '../weekly/paths'
import { pruneHiddenAnswers, questionText } from '../survey/visibleQuestions'
import '../components/survey/survey.css'

// 저장 뒤 S-09 예측 결과로 (경로는 팀장님 11/25 확정). S-09는 들어올 때 5-2를 다시 부르므로 응답을 넘기지 않음.
// replace: 뒤로 가기로 이미 저장한 설문에 돌아가지 않게 (다시 저장하면 409 ONBOARDING_ALREADY_DONE)
const AFTER_SURVEY_PATH = '/prediction'

type PageKind = 'ONBOARDING' | 'EDIT' | 'WEEKLY'
const TITLES: Record<PageKind, string> = { ONBOARDING: '건강 설문', EDIT: '건강 설문 수정', WEEKLY: '이번 주 설문' }
// 첫 문항에서 ‹ 를 누르면 나갈 곳. replace: 뒤로 가기로 설문 화면에 다시 돌아오지 않게 (가입 설문은 나갈 곳이 없음)
const EXIT_PATHS: Partial<Record<PageKind, string>> = { EDIT: '/my', WEEKLY: '/records' }
const WEEKLY_INTRO = '지난번 답을 미리 채워 뒀어요. 이번 주에 달라진 것만 고쳐 주세요.'

interface ServerError {
  message: string
  field: string | null
}

function Shell({ title, onBack, children }: { title: string; onBack?: () => void; children: ReactNode }) {
  return (
    <div className="survey-screen">
      <TopBar title={title} onBack={onBack} />
      <div className="survey-body">{children}</div>
    </div>
  )
}

export default function SurveyPage({ kind = 'ONBOARDING' }: { kind?: PageKind }) {
  const navigate = useNavigate()
  const { reload } = useAuth()
  const { gender, error } = useGender()
  const [loaded, setLoaded] = useState<LoadedSurvey | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0) // "다시 시도"를 누를 때마다 올려서 다시 불러옴

  // 문항(3-6)은 세 종류 모두 서버에서. 고치기는 3-2도 필수, 주간은 3-2 실패해도 빈 답으로 진행 (survey/loadSurvey.ts)
  useEffect(() => {
    let alive = true
    loadSurvey(kind, healthProfilesApi)
      .then((result) => {
        if (alive) setLoaded(result)
      })
      .catch(async (err: unknown) => {
        if (!alive) return
        if (kind !== 'ONBOARDING' && err instanceof ApiError && surveyErrorAction(err) === 'GO_ONBOARDING') {
          // 가입 설문 전 (3-6 409 또는 3-2 404, loadSurvey가 409 하나로 맞춤)
          // 내 정보가 "설문 했음"으로 남아 있으면 가드가 /onboarding을 홈으로 돌려보내서, 먼저 내 정보를 다시 받음
          await reload()
          if (alive) navigate('/onboarding', { replace: true })
          return
        }
        setLoadError('설문 문항을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.')
      })
    return () => {
      alive = false
    }
  }, [kind, navigate, reload, attempt])

  function retryLoad() {
    setLoadError(null)
    setLoaded(null)
    setAttempt((n) => n + 1)
  }

  const title = TITLES[kind]
  // 고치기·주간 설문은 하단 탭이 없는 화면이라, 불러오는 중·실패에도 나갈 ‹ 를 둠 (가입 설문은 나갈 곳이 없음)
  const exitPath = EXIT_PATHS[kind]
  const leave = exitPath ? () => navigate(exitPath, { replace: true }) : undefined
  const message = error ?? loadError
  if (message) {
    return (
      <Shell title={title} onBack={leave}>
        <p className="survey-error" role="alert">
          {message}
        </p>
        {!error && (
          <Button fullWidth onClick={retryLoad}>
            다시 시도
          </Button>
        )}
      </Shell>
    )
  }
  if (!gender || !loaded) {
    return (
      <Shell title={title} onBack={leave}>
        <p className="survey-help">불러오는 중이에요.</p>
      </Shell>
    )
  }
  const { def, latest } = loaded
  const prefill = kind === 'WEEKLY' ? weeklyAnswersFromProfile : answersFromProfile
  const initialAnswers = latest ? prefill(def, latest, gender) : {}
  const intro = kind === 'WEEKLY' && latest ? WEEKLY_INTRO : undefined // 미리 채운 답이 있을 때만
  return <SurveyFlow key={gender} gender={gender} kind={kind} initialDef={def} initialAnswers={initialAnswers} intro={intro} />
}

interface SurveyFlowProps {
  gender: Gender
  kind: PageKind
  initialDef: SurveyDefinition
  initialAnswers: SurveyAnswers
  intro?: string // 첫 문항 위 안내 한 줄 (주간 설문: 미리 채웠다는 안내)
}

function SurveyFlow({ gender, kind, initialDef, initialAnswers, intro }: SurveyFlowProps) {
  const navigate = useNavigate()
  const exitPath = EXIT_PATHS[kind]
  const { reload } = useAuth()
  const headingRef = useRef<HTMLHeadingElement>(null)

  const [def, setDef] = useState<SurveyDefinition>(initialDef)
  const [answers, setAnswers] = useState<SurveyAnswers>(initialAnswers)
  const [currentField, setCurrentField] = useState(
    () => kind === 'EDIT' ? '' : firstQuestion(initialDef, initialAnswers, gender)?.field ?? '',
  )
  const [submitting, setSubmitting] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [serverError, setServerError] = useState<ServerError | null>(null)

  // 보기를 누르면 잠깐 뒤 다음 문항으로 (survey/autoAdvance.ts). 그 사이 문항이 바뀌거나 화면을 떠나면 취소
  const advanceTimer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(advanceTimer.current), [currentField])

  // 문항이 바뀌면 제목으로 포커스를 옮겨 스크린리더가 새 질문을 읽게 함
  useEffect(() => {
    headingRef.current?.focus({ preventScroll: true })
  }, [currentField])

  if (kind === 'EDIT') {
    return (
      <Shell title={TITLES[kind]} onBack={() => { if (exitPath && !submitting) navigate(exitPath, { replace: true }) }}>{/* 저장 중에 나가면 저장이 끝난 뒤 관리 지수로 끌려감 */}
        {notice && (
          <p className="survey-notice" role="status">
            {notice}
          </p>
        )}
        <SurveyEditList
          def={def}
          answers={answers}
          gender={gender}
          openField={currentField}
          isChanged={hasChanges(def, initialAnswers, answers)}
          submitting={submitting}
          error={serverError?.message}
          onOpen={setCurrentField}
          onChange={(field, value) => {
            window.clearTimeout(advanceTimer.current) // 누른 직후 방향키로 바꾸면 숨겨진 문항이 열리지 않게
            setAnswer(field, value)
          }}
          onPick={pickInList}
          onSave={() => void submit(def, answers)}
        />
      </Shell>
    )
  }

  const question = def.questions.find((q) => q.field === currentField)
  if (!question) return null

  const previous = previousQuestion(def, answers, currentField, gender)
  const next = nextQuestion(def, answers, currentField, gender)
  const percent = progressPercent(def, answers, currentField, gender)
  const fieldError = validateAnswers(def, answers, gender).find((e) => e.field === currentField)
  const typed = answers[currentField] !== undefined && answers[currentField] !== null
  const title = questionText(question, gender)

  function setAnswer(field: string, value: AnswerValue | undefined) {
    setServerError(null)
    setNotice(null)
    // 앞 문항을 바꿔서 뒤 문항이 숨겨지면 그 답은 지움 (3-1이 건너뛸 문항에 값이 오면 400)
    setAnswers((prev) => pruneHiddenAnswers(def, { ...prev, [field]: value }, gender))
  }

  function pickOption(field: string, value: AnswerValue) {
    window.clearTimeout(advanceTimer.current)
    const target = autoAdvanceTarget(def, answers, field, value, gender)
    if (!target || submitting) return
    advanceTimer.current = window.setTimeout(() => {
      setServerError(null)
      setCurrentField((current) => (current === field ? target : current))
    }, AUTO_ADVANCE_DELAY_MS)
  }

  /** 고치기 목록 : 고른 줄을 닫고, 새로 답할 문항이 생겼으면 이어서 엶 */
  function pickInList(field: string, value: AnswerValue) {
    window.clearTimeout(advanceTimer.current)
    const picked = pruneHiddenAnswers(def, { ...answers, [field]: value }, gender)
    const target = nextOpenField(def, initialAnswers, picked, gender)
    advanceTimer.current = window.setTimeout(() => {
      setCurrentField((current) => (current === field ? target : current))
    }, AUTO_ADVANCE_DELAY_MS)
  }

  function goPrevious() {
    if (!previous) return
    setServerError(null)
    setCurrentField(previous.field)
  }

  async function handleNext() {
    if (fieldError || submitting) return
    if (next) {
      setServerError(null)
      setCurrentField(next.field)
      return
    }
    await submit(def, answers)
  }

  async function submit(currentDef: SurveyDefinition, currentAnswers: SurveyAnswers) {
    // 서버는 오류를 하나만 돌려주므로, 먼저 전부 검사해 빠진 문항으로 이동
    const errors = validateAnswers(currentDef, currentAnswers, gender)
    if (errors.length > 0) {
      setCurrentField(errors[0].field)
      return
    }
    setSubmitting(true)
    setServerError(null)
    try {
      await healthProfilesApi.postHealthProfile(buildSurveyRequest(currentDef, currentAnswers, gender))
      if (kind === 'WEEKLY') {
        navigate(WEEKLY_RECORDS_PATH, { replace: true }) // 이어서 주간 기록 6종 → S-09. replace: 뒤로 가기로 저장한 설문에 안 돌아가게
        return
      }
      await reload() // has_health_profile이 true로 바뀌어야 가드가 다시 설문으로 안 보냄
      navigate(AFTER_SURVEY_PATH, { replace: true })
    } catch (err) {
      await handleSubmitError(err)
    } finally {
      setSubmitting(false)
    }
  }

  // api.md 3-1 에러 목록의 "프론트 처리"
  async function handleSubmitError(err: unknown) {
    if (!(err instanceof ApiError)) {
      setServerError({ message: '설문을 저장하지 못했어요. 잠시 후 다시 시도해 주세요.', field: null })
      return
    }
    switch (surveyErrorAction(err)) {
      case 'RELOAD_DEFINITION': {
        // 설문 버전이 바뀜: 3-6을 다시 받아 화면을 새로 그림 (같은 field의 입력값은 유지)
        try {
          const fresh = await healthProfilesApi.getSurveyDefinition(def.kind)
          const kept = pruneHiddenAnswers(fresh, answers, gender)
          setDef(fresh)
          setAnswers(kept)
          setNotice('설문 문항이 바뀌어 다시 불러왔어요. 확인하고 다시 눌러 주세요.')
          const missing = validateAnswers(fresh, kept, gender)[0]
          const stay = fresh.questions.some((q) => q.field === currentField)
          const fallback = firstQuestion(fresh, kept, gender)?.field ?? currentField
          setCurrentField(missing?.field ?? (stay ? currentField : fallback))
        } catch {
          setServerError({ message: '설문 문항을 다시 불러오지 못했어요. 잠시 후 다시 시도해 주세요.', field: null })
        }
        return
      }
      case 'GO_ONBOARDING':
        await reload() // 409 ONBOARDING_REQUIRED (고치기·주간 설문인데 가입 설문이 없음). 내 정보를 다시 받아야 가드가 홈으로 안 튕김
        navigate('/onboarding', { replace: true })
        return
      case 'GO_HOME':
        await reload() // 이미 설문함(409) → 내 정보를 다시 받아야 홈에서 안 튕김
        navigate('/home')
        return
      case 'FOCUS_FIELD':
        // field가 이 화면의 문항이면 그 문항으로 이동, 모르는 값이면 문구만 보여 줌
        if (err.field && def.questions.some((q) => q.field === err.field)) setCurrentField(err.field)
        setServerError({ message: err.message, field: err.field })
        return
      case 'RECHECK_INPUT':
        setServerError({ message: '입력값을 확인해 주세요.', field: null })
        return
      default:
        setServerError({ message: err.message, field: null })
    }
  }

  return (
    <div className="survey-screen">
      <TopBar title={TITLES[kind]} onBack={previous ? goPrevious : exitPath ? () => navigate(exitPath, { replace: true }) : undefined} />
      <div className="survey-body">
        {notice && (
          <p className="survey-notice" role="status">
            {notice}
          </p>
        )}
        <SurveyProgress percent={percent} />
        {intro && !previous && <p className="survey-help">{intro}</p>}

        <h2 className="survey-title" id="survey-question" ref={headingRef} tabIndex={-1}>
          {title}
        </h2>
        {question.help && <p className="survey-help">{question.help}</p>}

        {question.type === 'NUMBER' ? (
          <NumberAnswer
            key={question.field}
            question={question}
            labelText={title}
            value={answers[question.field]}
            onChange={(v) => setAnswer(question.field, v)}
            error={typed ? fieldError?.message : undefined}
            onEnter={() => void handleNext()}
            enterKeyHint={next ? 'next' : 'done'}
          />
        ) : (
          <OptionList
            labelledBy="survey-question"
            options={question.options ?? []}
            value={answers[question.field]}
            onChange={(v) => setAnswer(question.field, v)}
            onPick={(v) => pickOption(question.field, v)}
          />
        )}

        {serverError && (
          <p className="survey-error" role="alert">
            {serverError.message}
          </p>
        )}

        <div className="survey-actions">
          <Button fullWidth onClick={handleNext} disabled={!!fieldError} loading={submitting}>
            {next ? '다음' : '완료'}
          </Button>
          {previous && (
            <Button variant="ghost" fullWidth onClick={goPrevious} disabled={submitting}>
              이전
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}
