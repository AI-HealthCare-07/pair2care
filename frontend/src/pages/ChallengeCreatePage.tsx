// frontend/src/pages/ChallengeCreatePage.tsx
// S-14 챌린지 만들기 (Figma M06, api.md 8-1 기본 목록 + 8-7 만들기). 저장하면 상세(S-15)로 (12/3)
//  - 1차는 기본 목록 7종에서 고르기만 (직접 만들기는 뒤로 미룸)
//  - "짝꿍과 함께"를 고르면 내 짝꿍(8-5) 중 한 명을 고름 (1:1 PAIR, 1:N은 아직). 짝꿍이 없으면 짝꿍 탭으로 안내 (12/4)
//    짝꿍 챌린지 API가 서버에 생기기 전(PAIR_CHALLENGE_API_READY = false)엔 실서버에서 "준비 중"으로 막아 둠
//  - 짝꿍 탭이나 초대 수락 화면에서 오면 ?partner=<user_id>로 그 짝꿍이 골라진 채로 시작
//  - 습관 카드는 하나만 고르는 radio (방향키로 옮기면 바로 선택, #127과 같은 방식). 목록을 못 불러오면 다시 시도
//  - S-13 목록에서 습관을 눌러 오면 ?template=<id>로 그 습관이 골라진 채로 시작 (12/4)
//  - 보내기 전엔 습관 선택, 제목 길이, 날짜 순서만 막고 나머지는 서버 400 문구를 그대로 보여 줌
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { createChallenge, dateInSeoul, listChallengeTemplates, type ChallengeTemplate } from '../api/challenges'
import { ApiError } from '../api/client'
import { isPairChallengeEnabled, listPairs, type Pair } from '../api/pairs'
import Button from '../components/common/Button'
import Chip from '../components/common/Chip'
import Input from '../components/common/Input'
import TopBar from '../components/common/TopBar'
import { moveRadioFocus } from '../components/common/radioKeys'
import HabitIcon from '../components/challenge/HabitIcon'
import '../components/challenge/challenge.css'
import {
  MAX_TIMES_PER_WEEK,
  MIN_TIMES_PER_WEEK,
  clampTimesPerWeek,
  formErrors,
  toCreateRequest,
  type ChallengeForm,
  type ChallengeFormErrors,
} from '../challenges/challengeForm'

export default function ChallengeCreatePage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const presetId = Number(searchParams.get('template')) || null
  const presetPartner = (isPairChallengeEnabled && Number(searchParams.get('partner'))) || null
  const [partners, setPartners] = useState<Pair[] | null>(null)
  const [partnersError, setPartnersError] = useState<string | null>(null)
  const [today] = useState(() => dateInSeoul())
  const [templates, setTemplates] = useState<ChallengeTemplate[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [loadKey, setLoadKey] = useState(0) // 다시 시도하면 늘려서 목록을 다시 부름
  const [form, setForm] = useState<ChallengeForm>({
    templateId: null,
    templateTitle: '',
    title: '',
    timesPerWeek: 3,
    startsOn: today,
    endsOn: '',
    mode: presetPartner ? 'PAIR' : 'SOLO',
    partnerUserId: presetPartner,
  })
  const [errors, setErrors] = useState<ChallengeFormErrors>({})
  const [serverError, setServerError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  // 저장을 기다리는 동안 뒤로 가서 화면을 떠났으면, 끝난 뒤 상세로 다시 끌고 가지 않음 (#258 CodeRabbit)
  const mounted = useRef(true)
  const detailsRef = useRef<HTMLDivElement>(null) // 습관을 고른 뒤 내려 줄 자리 (챌린지 이름 칸 위)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])
  const back = () => navigate('/challenges', { replace: true })

  useEffect(() => {
    const controller = new AbortController()
    listChallengeTemplates(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setTemplates(items)
        const preset = items.find((template) => template.id === presetId)
        if (preset)
          setForm((prev) =>
            prev.templateId === null
              ? { ...prev, templateId: preset.id, templateTitle: preset.title, timesPerWeek: preset.default_times_per_week }
              : prev,
          )
      })
      .catch((problem: unknown) => {
        if (controller.signal.aborted) return
        setLoadError(problem instanceof ApiError ? problem.message : '습관 목록을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.')
      })
    return () => controller.abort()
  }, [loadKey, presetId])

  useEffect(() => {
    if (!isPairChallengeEnabled) return
    const controller = new AbortController()
    listPairs('ACCEPTED', controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setPartners(items)
        // 주소로 넘어온 짝꿍이 내 짝꿍 목록에 없으면 고른 걸 풀어 둠 (초대는 수락된 짝꿍에게만, #283 CodeRabbit)
        setForm((prev) =>
          prev.partnerUserId != null && !items.some((pair) => pair.partner?.user_id === prev.partnerUserId)
            ? { ...prev, partnerUserId: null }
            : prev,
        )
      })
      .catch((problem: unknown) => {
        if (!controller.signal.aborted) setPartnersError(problem instanceof ApiError ? problem.message : '짝꿍 목록을 불러오지 못했어요.')
      })
    return () => controller.abort()
  }, [])

  function pickMode(mode: 'SOLO' | 'PAIR') {
    setForm((prev) => ({ ...prev, mode, partnerUserId: mode === 'SOLO' ? null : prev.partnerUserId }))
    setErrors((prev) => ({ ...prev, partner: undefined }))
  }

  function pickPartner(userId: number) {
    setForm((prev) => ({ ...prev, partnerUserId: userId }))
    setErrors((prev) => ({ ...prev, partner: undefined }))
  }

  function retryLoad() {
    setLoadError(null)
    setTemplates(null)
    setLoadKey((key) => key + 1)
  }

  function handleHabitKeys(event: KeyboardEvent<HTMLDivElement>) {
    const next = moveRadioFocus(event)
    if (next !== null && templates) pick(templates[next])
  }

  // 손가락으로 습관을 고르면 아래 이름, 횟수 칸이 보이게 내려 줌 (12/8, 고른 뒤 직접 스크롤해야 해서).
  // 키보드로 고를 때(detail 0, 화살표)는 고르던 자리를 지키려고 안 내림
  function scrollToDetails() {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    detailsRef.current?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' })
  }

  function pick(template: ChallengeTemplate) {
    setForm((prev) => ({
      ...prev,
      templateId: template.id,
      templateTitle: template.title,
      timesPerWeek: template.default_times_per_week,
    }))
    setErrors((prev) => ({ ...prev, template: undefined }))
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (saving) return
    const found = formErrors(form, today)
    if (form.mode === 'PAIR' && !partners?.some((pair) => pair.partner?.user_id === form.partnerUserId))
      found.partner = '함께할 짝꿍을 골라 주세요.'
    setErrors(found)
    if (Object.keys(found).length > 0) return
    setServerError(null)
    setSaving(true)
    try {
      const { id, crisisNotice } = await createChallenge(toCreateRequest(form))
      // 109 안내는 상세 화면 위에 띄움 (만들자마자 넘어가서 여기선 보일 틈이 없음, REQ-NFR-015)
      if (mounted.current) navigate(`/challenges/${id}`, { replace: true, state: { crisis_notice: crisisNotice } })
    } catch (problem) {
      if (!mounted.current) return
      setServerError(problem instanceof ApiError ? problem.message : '챌린지를 만들지 못했어요. 잠시 후 다시 시도해 주세요.')
      setSaving(false)
    }
  }

  return (
    <div className="challenge-form-screen">
      <TopBar title="챌린지 만들기" onBack={back} />
      <form className="challenge-form" onSubmit={(event) => void submit(event)} noValidate>
        <fieldset>
          <legend id="habit-legend">어떤 습관을 만들까요?</legend>
          {templates === null && !loadError && <p role="status">습관 목록을 불러오고 있어요.</p>}
          {loadError && (
            <div className="challenge-retry">
              <p className="challenge-alert" role="alert">
                {loadError}
              </p>
              <Button variant="secondary" onClick={retryLoad}>
                다시 시도
              </Button>
            </div>
          )}
          {templates && (
            <div className="habit-grid" role="radiogroup" aria-labelledby="habit-legend" onKeyDown={handleHabitKeys}>
              {templates.map((template, index) => {
                const selected = form.templateId === template.id
                const tabbable = form.templateId === null ? index === 0 : selected
                return (
                  <button
                    key={template.id}
                    type="button"
                    className="habit-tile"
                    role="radio"
                    aria-checked={selected}
                    tabIndex={tabbable ? 0 : -1}
                    onClick={(event) => {
                      pick(template)
                      if (event.detail > 0) scrollToDetails()
                    }}
                  >
                    <HabitIcon category={template.category} selected={selected} />
                    {template.title}
                  </button>
                )
              })}
            </div>
          )}
          {errors.template && (
            <p className="challenge-alert" role="alert">
              {errors.template}
            </p>
          )}
        </fieldset>

        <div ref={detailsRef} className="challenge-create__details" aria-hidden="true" />
        <Input
          label="챌린지 이름"
          hint="비워 두면 고른 습관 이름으로 만들어요"
          placeholder={form.templateTitle || '예) 점심 먹고 10분 걷기'}
          value={form.title}
          maxLength={100}
          onChange={(event) => setForm((prev) => ({ ...prev, title: event.target.value }))}
          error={errors.title}
        />

        <fieldset>
          <legend>일주일에 몇 번 할까요?</legend>
          <div className="times-stepper">
            <button
              type="button"
              aria-label="한 번 줄이기"
              disabled={form.timesPerWeek <= MIN_TIMES_PER_WEEK}
              onClick={() => setForm((prev) => ({ ...prev, timesPerWeek: clampTimesPerWeek(prev.timesPerWeek - 1) }))}
            >
              −
            </button>
            <output aria-live="polite">주 {form.timesPerWeek}회</output>
            <button
              type="button"
              aria-label="한 번 늘리기"
              disabled={form.timesPerWeek >= MAX_TIMES_PER_WEEK}
              onClick={() => setForm((prev) => ({ ...prev, timesPerWeek: clampTimesPerWeek(prev.timesPerWeek + 1) }))}
            >
              +
            </button>
          </div>
        </fieldset>

        <Input
          label="시작일"
          type="date"
          min={today}
          value={form.startsOn}
          onChange={(event) => setForm((prev) => ({ ...prev, startsOn: event.target.value }))}
          error={errors.startsOn}
        />
        <Input
          label="종료일"
          type="date"
          min={form.startsOn || today}
          hint="비워 두면 기한 없이 계속해요"
          value={form.endsOn}
          onChange={(event) => setForm((prev) => ({ ...prev, endsOn: event.target.value }))}
          error={errors.endsOn}
        />

        <fieldset>
          <legend>누구와 할까요?</legend>
          <div className="mode-choices" role="radiogroup" aria-label="함께하는 사람">
            <Chip mode="radio" selected={form.mode !== 'PAIR'} onClick={() => pickMode('SOLO')}>
              혼자 하기
            </Chip>
            <Chip mode="radio" selected={form.mode === 'PAIR'} disabled={!isPairChallengeEnabled} onClick={() => pickMode('PAIR')}>
              {isPairChallengeEnabled ? '짝꿍과 함께' : '짝꿍과 함께 (준비 중)'}
            </Chip>
          </div>
          {form.mode === 'PAIR' && (
            <>
              {partners === null && !partnersError && <p role="status">짝꿍 목록을 불러오고 있어요.</p>}
              {partnersError && (
                <p className="challenge-alert" role="alert">
                  {partnersError}
                </p>
              )}
              {partners?.length === 0 && (
                <p className="challenge-muted">
                  아직 짝꿍이 없어요. <Link to="/pairs">짝꿍 탭</Link>에서 초대 링크를 보내 보세요.
                </p>
              )}
              {partners && partners.length > 0 && (
                <div className="mode-choices" role="radiogroup" aria-label="함께할 짝꿍">
                  {partners.map((pair) =>
                    pair.partner ? (
                      <Chip
                        key={pair.pair_id}
                        mode="radio"
                        selected={form.partnerUserId === pair.partner.user_id}
                        onClick={() => pair.partner && pickPartner(pair.partner.user_id)}
                      >
                        {pair.partner.nickname}
                      </Chip>
                    ) : null,
                  )}
                </div>
              )}
              <p className="challenge-muted">짝꿍에게는 닉네임과 날짜별 완료 여부만 보여요.</p>
              {errors.partner && (
                <p className="challenge-alert" role="alert">
                  {errors.partner}
                </p>
              )}
            </>
          )}
        </fieldset>

        {serverError && (
          <p className="challenge-alert" role="alert">
            {serverError}
          </p>
        )}
        <Button type="submit" fullWidth loading={saving}>
          {saving ? '챌린지를 만들고 있어요' : '챌린지 시작하기'}
        </Button>
      </form>
    </div>
  )
}
