// frontend/src/pages/ChallengeCreatePage.tsx
// S-14 챌린지 만들기 (Figma M06, api.md 8-1 기본 목록 + 8-7 만들기). 저장하면 상세(S-15)로 (12/3)
//  - 기본 목록 7종에서 고르거나 직접 만들기 (12/16 멘토링 "너무 스태틱" → 직접 만들기 열기). 직접 만들기는 ?template=custom,
//    이름은 꼭 써야 하고 굶기, 약 끊기 같은 목표는 서버가 400 (api.md 8-7)
//  - "짝꿍과 함께"를 고르면 내 짝꿍(8-5) 중 한 명을 고름 (1:1 PAIR, 1:N은 아직). 짝꿍이 없으면 짝꿍 탭으로 안내 (12/4)
//    짝꿍 챌린지 API가 서버에 생기기 전(PAIR_CHALLENGE_API_READY = false)엔 실서버에서 "준비 중"으로 막아 둠
//  - 짝꿍 탭이나 초대 수락 화면에서 오면 ?partner=<user_id>로 그 짝꿍이 골라진 채로 시작
//  - 두 화면으로 나눔 (12/10, 고른 습관인데 7개 타일부터 다시 보여 주고 아래로 내려야 해서 어색했음)
//    ① ?template 없음 : 습관 고르기만. 누르면 ?template=<id>로 넘어감 (뒤로 가면 ①)
//    ② ?template=<id> : 고른 습관 한 줄 + 이름, 횟수, 날짜, 누구와. S-13 목록에서 습관을 누르면 바로 ②
//    ?partner는 ①에서 ②로 넘어갈 때도 그대로 넘김. 없는 습관 id면 ①로 돌려보냄. 목록을 못 불러오면 다시 시도
//  - 화면 개선안 M06 (12/15) : 시작 버튼 바로 위에 무엇을, 기간, 주 몇 회 + 누구와 한 줄 요약
//  - 물 마시기 (12/23) : 설문 몸무게로 하루 잔 수를 채워 두고 -/+로 바꿈. 짝꿍과 함께면 잔 수를 숨기고 이름은 "물 마시기"
//  - 보내기 전엔 습관 선택, 제목 길이, 날짜 순서만 막고 나머지는 서버 400 문구를 그대로 보여 줌
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { createChallenge, dateInSeoul, listChallengeTemplates, type ChallengeTemplate } from '../api/challenges'
import { ApiError } from '../api/client'
import { isPairChallengeEnabled, listPairs, type Pair } from '../api/pairs'
import Button from '../components/common/Button'
import Chip from '../components/common/Chip'
import Input from '../components/common/Input'
import TopBar from '../components/common/TopBar'
import HabitIcon from '../components/challenge/HabitIcon'
import { CalendarIcon } from '../components/common/UiIcons'
import '../components/challenge/challenge.css'
import {
  MAX_TIMES_PER_WEEK,
  MIN_TIMES_PER_WEEK,
  clampTimesPerWeek,
  defaultTitle,
  formErrors,
  formSummary,
  toCreateRequest,
  type ChallengeForm,
  type ChallengeFormErrors,
} from '../challenges/challengeForm'
import { useRecommendedCups } from '../challenges/useRecommendedCups'
import { CUP_ML, DEFAULT_CUPS, MAX_CUPS, MIN_CUPS, clampCups } from '../challenges/waterGoal'
import { WaterCaution } from '../components/challenge/WaterGoalNote'

export default function ChallengeCreatePage() {
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const isCustom = searchParams.get('template') === 'custom'
  const presetId = isCustom ? null : Number(searchParams.get('template')) || null
  const presetTimes = Number(searchParams.get('times')) || null // 다시 도전하기 : 지난 챌린지의 주 목표 (#354)
  const presetPartner = (isPairChallengeEnabled && Number(searchParams.get('partner'))) || null
  const [partners, setPartners] = useState<Pair[] | null>(null)
  const [partnersError, setPartnersError] = useState<string | null>(null)
  // 보내고 아직 수락 전인 초대 수 (현지 의견, 12/11). 불러오는 중 undefined, 못 불러왔으면 null
  const [pendingCount, setPendingCount] = useState<number | null>()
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
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])
  /** ①, ② 주소. ?partner는 늘 그대로 넘김 */
  function createPath(templateId: number | 'custom' | null): string {
    const params = new URLSearchParams()
    if (templateId !== null) params.set('template', String(templateId))
    const partner = searchParams.get('partner')
    if (partner) params.set('partner', partner)
    const query = params.toString()
    return '/challenges/new' + (query ? '?' + query : '')
  }
  const preset = templates?.find((template) => template.id === presetId) ?? null
  // ②로 오거나 다른 습관으로 바꾸면 그 습관과 기본 횟수로 (렌더 중에 맞춤, effect로 하면 한 번 더 그림)
  if (preset && form.templateId !== preset.id)
    setForm((prev) => ({ ...prev, isCustom: false, templateId: preset.id, templateTitle: preset.title, timesPerWeek: presetTimes ? clampTimesPerWeek(presetTimes) : preset.default_times_per_week }))
  if (isCustom && !form.isCustom)
    setForm((prev) => ({ ...prev, isCustom: true, templateId: null, templateTitle: '', timesPerWeek: presetTimes ? clampTimesPerWeek(presetTimes) : 3 }))
  const isDetails = presetId !== null || isCustom
  // 물 마시기 : 직접 고른 잔 수 > 몸무게로 권하는 잔 수 > 6잔
  const isWater = preset?.category === 'WATER'
  const recommended = useRecommendedCups(isWater)
  const [chosenCups, setChosenCups] = useState<number | null>(null)
  const cups = chosenCups ?? recommended ?? DEFAULT_CUPS
  const draft: ChallengeForm = { ...form, waterCups: isWater ? cups : null }
  // ②에서 뒤로 : 들어온 곳(① 또는 S-13)으로. 주소를 바로 열었으면(앞 기록 없음) ①로, partner는 그대로 (#340 CodeRabbit)
  // ①에서 뒤로 : 목록
  function back() {
    if (saving) return // 저장 중엔 머묾 (위 submit 참고)
    if (!isDetails) navigate('/challenges', { replace: true })
    else if (location.key !== 'default') navigate(-1)
    else navigate(createPath(null), { replace: true })
  }

  useEffect(() => {
    const controller = new AbortController()
    listChallengeTemplates(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setTemplates(items)
      })
      .catch((problem: unknown) => {
        if (controller.signal.aborted) return
        setLoadError(problem instanceof ApiError ? problem.message : '습관 목록을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.')
      })
    return () => controller.abort()
  }, [loadKey])


  useEffect(() => {
    if (!isPairChallengeEnabled) return
    const controller = new AbortController()
    // 보낸 초대는 안내 문구에만 써서 따로 부름. 기다리거나 실패해도 짝꿍 고르기와 저장은 막지 않음 (#369 CodeRabbit)
    // 못 불러오면 null로 두고, 짝꿍이 없을 때만 실패 문구로 (현지 리뷰)
    listPairs('PENDING', controller.signal)
      .then((pending) => {
        if (!controller.signal.aborted) setPendingCount(pending.length)
      })
      .catch(() => {
        if (!controller.signal.aborted) setPendingCount(null)
      })
    listPairs('ACCEPTED', controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setPartners(items)
        // 주소로 넘어온 짝꿍이 내 짝꿍 목록에 없으면 고른 걸 풀어 둠 (초대는 수락된 짝꿍에게만, #283 CodeRabbit)
        setForm((prev) =>
          prev.partnerUserId != null && !items.some((pair) => pair.partner?.user_id === prev.partnerUserId)
            ? { ...prev, mode: 'SOLO', partnerUserId: null } // 풀 칩이 없을 수 있어서 짝꿍 없이 시작하게 (#369 CodeRabbit)
            : prev,
        )
      })
      .catch((problem: unknown) => {
        if (controller.signal.aborted) return
        setPartnersError(problem instanceof ApiError ? problem.message : '짝꿍 목록을 불러오지 못했어요.')
        setForm((prev) => ({ ...prev, mode: 'SOLO', partnerUserId: null })) // 짝꿍을 확인할 수 없으니 짝꿍 없이만 시작
      })
    return () => controller.abort()
  }, [])

  // 짝꿍은 골라도 되고 안 골라도 됨. 고른 짝꿍을 다시 누르면 풀림 (지희 의견, 12/11)
  function pickPartner(userId: number) {
    setForm((prev) =>
      prev.partnerUserId === userId ? { ...prev, mode: 'SOLO', partnerUserId: null } : { ...prev, mode: 'PAIR', partnerUserId: userId },
    )
    setErrors((prev) => ({ ...prev, partner: undefined }))
  }

  function retryLoad() {
    setLoadError(null)
    setTemplates(null)
    setLoadKey((key) => key + 1)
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
    // 저장하는 동안은 다른 습관, 뒤로 버튼을 막음. 그래도 브라우저 뒤로 가기로 ①에 갔으면 결과를 버리지 않고 만든 챌린지 상세로 보냄
    // (버리면 서버엔 이미 생겼는데 모르고 다시 저장해서 두 개가 됨, #340 현지 리뷰)
    try {
      const { id, crisisNotice } = await createChallenge(toCreateRequest(draft))
      // 109 안내는 상세 화면 위에 띄움 (만들자마자 넘어가서 여기선 보일 틈이 없음, REQ-NFR-015)
      if (!mounted.current) return
      // 짝꿍도 보낸 초대도 없으면 상세에서 짝꿍 초대를 한 번 안내 (만드는 도중엔 화면을 떠나지 않게, 지희 의견)
      const pairHint = isPairChallengeEnabled && partners?.length === 0 && pendingCount === 0
      navigate(`/challenges/${id}`, { replace: true, state: { crisis_notice: crisisNotice, pair_hint: pairHint } })
    } catch (problem) {
      if (!mounted.current) return
      setServerError(problem instanceof ApiError ? problem.message : '챌린지를 만들지 못했어요. 잠시 후 다시 시도해 주세요.')
      setSaving(false)
    }
  }

  const waitingPartners = isPairChallengeEnabled && form.mode === 'PAIR' && partners === null && !partnersError
  const loading = templates === null && !loadError && <p role="status">습관 목록을 불러오고 있어요.</p>
  const retry = loadError && (
    <div className="challenge-retry">
      <p className="challenge-alert" role="alert">
        {loadError}
      </p>
      <Button variant="secondary" onClick={retryLoad}>
        다시 시도
      </Button>
    </div>
  )

  // 없는 습관 id로 ②에 오면 ①로 (목록을 받은 뒤에만 판단)
  if (isDetails && !isCustom && templates && !preset) return <Navigate to={createPath(null)} replace />

  if (!isDetails)
    return (
      <div className="challenge-form-screen">
        <TopBar title="챌린지 만들기" onBack={back} />
        <section className="challenge-form" aria-labelledby="habit-heading">
          <h2 id="habit-heading" className="challenge-step-title">
            어떤 습관을 만들까요?
          </h2>
          {loading}
          {retry}
          {templates && (
            <ul className="habit-grid habit-grid--list">
              {/* 직접 만들기를 맨 앞에 (12/16 지연) */}
              <li>
                <Link className="habit-tile" to={createPath('custom')}>
                  <HabitIcon category={null} selected={false} />
                  직접 만들기
                </Link>
              </li>
              {templates.map((template) => (
                <li key={template.id}>
                  <Link className="habit-tile" to={createPath(template.id)}>
                    <HabitIcon category={template.category} selected={false} />
                    {template.title}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    )

  return (
    <div className="challenge-form-screen">
      <TopBar title="챌린지 만들기" onBack={back} />
      <form className="challenge-form" onSubmit={(event) => void submit(event)} noValidate>
        {!isCustom && loading}
        {!isCustom && retry}
        {/* 고른 습관이 나오기 전(목록 불러오는 중, 실패)엔 아래 칸을 숨김. 저장해도 반응이 없던 문제 (#340 현지 리뷰). 직접 만들기는 목록이 필요 없음 */}
        {(preset || isCustom) && (
          <>
            <div className="habit-picked">
              <HabitIcon category={preset ? preset.category : null} selected />
              <strong>{isWater ? defaultTitle(draft) : preset ? preset.title : '직접 만들기'}</strong>
              <Link
                className="habit-picked__change"
                to={createPath(null)}
                aria-disabled={saving || undefined}
                onClick={(event) => saving && event.preventDefault()}
              >
                다른 습관
              </Link>
            </div>

            <Input
              label="챌린지 이름"
              hint={isCustom ? '굶기, 약 끊기처럼 몸에 해로울 수 있는 목표는 만들 수 없어요' : '비워 두면 고른 습관 이름으로 만들어요'}
              placeholder={isCustom ? '예) 단 음료 대신 보리차' : defaultTitle(draft) || '예) 점심 먹고 10분 걷기'}
              value={form.title}
              maxLength={100}
              onChange={(event) => setForm((prev) => ({ ...prev, title: event.target.value }))}
              error={errors.title}
            />

            {isWater && (
              <fieldset>
                <legend>{form.mode === 'PAIR' ? '하루에 마실 물의 양' : '하루에 몇 잔 마실까요?'}</legend>
                {form.mode === 'PAIR' ? (
                  <p className="challenge-muted">짝꿍에게는 잔 수가 보이지 않아요. 나에게 맞는 잔 수는 챌린지를 시작한 뒤 내 화면에서 볼 수 있어요.</p>
                ) : (
                  <>
                    <div className="times-stepper">
                      <button type="button" aria-label="한 잔 줄이기" disabled={cups <= MIN_CUPS} onClick={() => setChosenCups(clampCups(cups - 1))}>
                        −
                      </button>
                      <output aria-live="polite">하루 {cups}잔</output>
                      <button type="button" aria-label="한 잔 늘리기" disabled={cups >= MAX_CUPS} onClick={() => setChosenCups(clampCups(cups + 1))}>
                        +
                      </button>
                    </div>
                    <p className="challenge-muted">
                      {recommended === null
                        ? `한 잔은 ${CUP_ML}mL예요.`
                        : `설문에 답한 몸무게로 계산하면 하루 ${recommended}잔쯤이에요 (한 잔 ${CUP_ML}mL).`}
                      {form.title.trim() && ' 이름을 직접 쓰면 잔 수는 이름에 들어가지 않아요.'}
                    </p>
                  </>
                )}
                <WaterCaution />
              </fieldset>
            )}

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

            {/* 짝꿍 칸 (12/11 팀 의견) : "혼자"를 고르는 칩 없이, 짝꿍이 있을 때만 고르기 (안 고르면 그대로 시작)
                불러오는 중엔 아무것도 안 보이고, 실패하면 실패 문구만 (짝꿍 없음 안내가 잘못 뜨지 않게, 현지 의견) */}
            {isPairChallengeEnabled && (partnersError || (partners?.length === 0 && pendingCount === null)) && (
              <p className="challenge-alert" role="alert">
                {partnersError || '짝꿍 목록을 불러오지 못했어요.'}
              </p>
            )}
            {isPairChallengeEnabled && !partnersError && partners && partners.length > 0 && (
              <fieldset>
                <legend>
                  짝꿍과 함께할까요? <span className="challenge-muted">(선택)</span>
                </legend>
                <div className="mode-choices" role="group" aria-label="함께할 짝꿍">
                  {partners.map((pair) =>
                    pair.partner ? (
                      <Chip
                        key={pair.pair_id}
                        selected={form.partnerUserId === pair.partner.user_id}
                        onClick={() => pair.partner && pickPartner(pair.partner.user_id)}
                      >
                        {pair.partner.nickname}
                      </Chip>
                    ) : null,
                  )}
                </div>
                <p className="challenge-muted">
                  고르지 않아도 바로 시작할 수 있어요.
                  <br />
                  짝꿍에게는 닉네임, 챌린지 이름, 주간 목표 횟수, 날짜별 완료 여부가 보여요. 건강 수치는 보이지 않아요.
                </p>
                {errors.partner && (
                  <p className="challenge-alert" role="alert">
                    {errors.partner}
                  </p>
                )}
              </fieldset>
            )}
            {isPairChallengeEnabled && !partnersError && partners?.length === 0 && typeof pendingCount === 'number' && (
              <p className="challenge-muted">
                {pendingCount > 0 ? (
                  <>
                    보낸 초대를 기다리고 있어요.
                    <br />
                    짝꿍이 수락하면 함께하는 챌린지도 만들 수 있어요.
                  </>
                ) : (
                  <>
                    짝꿍이 생기면 함께하는 챌린지도 만들 수 있어요.
                    <br />
                    서로 완료한 날을 볼 수 있어요.
                  </>
                )}
              </p>
            )}

            {(() => {
              const partnerName = partners?.find((pair) => pair.partner?.user_id === form.partnerUserId)?.partner?.nickname ?? null
              const summary = formSummary(draft, partnerName)
              return (
                <div className="create-summary" aria-live="polite">
                  <CalendarIcon size={20} />
                  <p>
                    <strong>{summary.what}</strong>
                    <span>{summary.who}</span>
                  </p>
                </div>
              )
            })()}
            {serverError && (
              <p className="challenge-alert" role="alert">
                {serverError}
              </p>
            )}
            {/* 짝꿍을 정해 들어왔는데(?partner) 목록이 아직이면 잠깐 막음. 오류가 짝꿍 칸 안에 있어 안 보이는 걸 막음 (#369 현지, CodeRabbit) */}
            <Button type="submit" fullWidth loading={saving || waitingPartners}>
              {saving ? '챌린지를 만들고 있어요' : waitingPartners ? '짝꿍 목록을 불러오고 있어요' : '챌린지 시작하기'}
            </Button>
          </>
        )}
      </form>
    </div>
  )
}
