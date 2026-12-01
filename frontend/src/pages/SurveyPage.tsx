// frontend/src/pages/SurveyPage.tsx
// S-06 가입 설문 (Figma M02) · REQ-PROF-001, PRED-004 · api.md 3-1(저장)·3-6(문항 정의)
// /survey/edit: 마이에서 설문 고치기 (api.md 3-4). 같은 화면에 3-2 최근 설문으로 답을 미리 채우고 kind EDIT로 저장
// /survey/weekly: S-11 주간 재설문 앞부분. 문항은 3-6 kind=WEEKLY(사람마다 달라서 상수 대신 서버에서), 3-2로 미리 채움
//   → 저장 뒤 주간 기록 6종(/survey/weekly/records) → S-09. 진입은 기록 탭 "이번 주 설문" 카드 (12/1 팀 결정)
// 한 화면에 한 문항, 진행률(남은 문항 기준 %), 이전·다음. 건너뛰기로 사람마다 문항 수가 다름.
// 흐름: 문항 정의(상수) → 보일 문항 계산 → 답 → 마지막에서 3-1 저장 → 결과 화면으로 이동

import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { healthProfilesApi } from '../api/healthProfilesApi'
import { ApiError } from '../api/client'
import { surveyErrorAction, type HealthProfile } from '../api/healthProfiles'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import NumberAnswer from '../components/survey/NumberAnswer'
import OptionList from '../components/survey/OptionList'
import SurveyProgress from '../components/survey/SurveyProgress'
import { SURVEY_DEFINITION_ONBOARDING } from '../survey/definition'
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
// ONBOARDING·EDIT는 아직 상수 (3-6 fetch 전환은 설문 v1.2 PR 뒤, 결정 7번). WEEKLY는 처음부터 3-6
const DEFINITIONS: Record<'ONBOARDING' | 'EDIT', SurveyDefinition> = {
  ONBOARDING: SURVEY_DEFINITION_ONBOARDING,
  EDIT: { ...SURVEY_DEFINITION_ONBOARDING, kind: 'EDIT' }, // 3-6: EDIT는 가입 설문과 같은 21문항·같은 버전
}
const TITLES: Record<PageKind, string> = { ONBOARDING: '건강 설문', EDIT: '설문 고치기', WEEKLY: '이번 주 설문' }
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
  const { gender, error } = useGender()
  const [latest, setLatest] = useState<HealthProfile | null>(null)
  const [latestError, setLatestError] = useState<string | null>(null)
  const [weeklyDef, setWeeklyDef] = useState<SurveyDefinition | null>(null)
  const [weeklyReady, setWeeklyReady] = useState(false)

  // 고치기: 3-2 최근 설문으로 답을 미리 채움 (설문 전 사용자는 가드가 S-06으로 보내서 여기선 404가 안 나옴)
  useEffect(() => {
    if (kind !== 'EDIT') return
    let alive = true
    healthProfilesApi
      .getLatestHealthProfile()
      .then((profile) => {
        if (alive) setLatest(profile)
      })
      .catch(() => {
        if (alive) setLatestError('지난 설문을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.')
      })
    return () => {
      alive = false
    }
  }, [kind])

  // 주간 재설문: 문항(3-6 WEEKLY)은 꼭 필요, 미리 채우기(3-2)는 실패해도 빈 답으로 진행
  useEffect(() => {
    if (kind !== 'WEEKLY') return
    let alive = true
    Promise.all([
      healthProfilesApi.getSurveyDefinition('WEEKLY'),
      healthProfilesApi.getLatestHealthProfile().catch(() => null),
    ])
      .then(([def, profile]) => {
        if (!alive) return
        setWeeklyDef(def)
        setLatest(profile)
        setWeeklyReady(true)
      })
      .catch((err: unknown) => {
        if (!alive) return
        if (err instanceof ApiError && surveyErrorAction(err) === 'GO_ONBOARDING') {
          navigate('/onboarding', { replace: true }) // 409 ONBOARDING_REQUIRED (가입 설문 전)
          return
        }
        setLatestError('설문 문항을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.')
      })
    return () => {
      alive = false
    }
  }, [kind, navigate])

  const title = TITLES[kind]
  // 고치기·주간 설문은 하단 탭이 없는 화면이라, 불러오는 중·실패에도 나갈 ‹ 를 둠 (가입 설문은 나갈 곳이 없음)
  const exitPath = EXIT_PATHS[kind]
  const leave = exitPath ? () => navigate(exitPath, { replace: true }) : undefined
  const message = error ?? latestError
  if (message) {
    return (
      <Shell title={title} onBack={leave}>
        <p className="survey-error" role="alert">
          {message}
        </p>
      </Shell>
    )
  }
  const loading = !gender || (kind === 'EDIT' && !latest) || (kind === 'WEEKLY' && !weeklyReady)
  if (loading || !gender) {
    return (
      <Shell title={title} onBack={leave}>
        <p className="survey-help">불러오는 중이에요.</p>
      </Shell>
    )
  }
  if (kind === 'WEEKLY' && weeklyDef) {
    const initialAnswers = latest ? weeklyAnswersFromProfile(weeklyDef, latest, gender) : {}
    const intro = latest ? WEEKLY_INTRO : undefined // 미리 채운 답이 있을 때만
    return (
      <SurveyFlow key={gender} gender={gender} kind={kind} initialDef={weeklyDef} initialAnswers={initialAnswers} intro={intro} />
    )
  }
  const def = DEFINITIONS[kind === 'EDIT' ? 'EDIT' : 'ONBOARDING']
  const initialAnswers = latest ? answersFromProfile(def, latest, gender) : {}
  return <SurveyFlow key={gender} gender={gender} kind={kind} initialDef={def} initialAnswers={initialAnswers} />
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
    () => firstQuestion(initialDef, initialAnswers, gender)?.field ?? '',
  )
  const [submitting, setSubmitting] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [serverError, setServerError] = useState<ServerError | null>(null)

  // 문항이 바뀌면 제목으로 포커스를 옮겨 스크린리더가 새 질문을 읽게 함
  useEffect(() => {
    headingRef.current?.focus({ preventScroll: true })
  }, [currentField])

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
        navigate('/onboarding', { replace: true }) // 409 ONBOARDING_REQUIRED (고치기·주간 설문인데 가입 설문이 없음)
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
          />
        ) : (
          <OptionList
            labelledBy="survey-question"
            options={question.options ?? []}
            value={answers[question.field]}
            onChange={(v) => setAnswer(question.field, v)}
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
