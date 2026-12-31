// frontend/src/pages/MealPickPage.tsx
// S-22 음식 고르기 (Figma M10) · REQ-FOOD-001·002 · api.md 10-2, 10-4, 10-5, 10-6, 10-8
// 흐름: 분석 중 → (완료) 후보 5개에서 고르기 / (실패) 다시 분석 · 직접 고르기(C-02) → PATCH → S-23
// 여러 장을 올렸으면(state.queue) 저장하거나 건너뛸 때 S-23 대신 다음 사진으로, 마지막이면 식단 목록으로

import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import { mealsApi } from '../api/mealsApi'
import { MealApiError, type MealDetail, type Portion } from '../api/meals'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import CandidateCard from '../components/meal/CandidateCard'
import DeleteMealButton from '../components/meal/DeleteMealButton'
import ExtraFoods from '../components/meal/ExtraFoods'
import FoodSearch, { FoodSearchButton } from '../components/meal/FoodSearch'
import MealPhoto from '../components/meal/MealPhoto'
import { retryMessage, retryState } from '../components/meal/mealRetry'
import MedicalNotice from '../components/common/MedicalNotice'
import Skeleton from '../components/common/Skeleton'
import PortionChips from '../components/meal/PortionChips'
import ReplaceMealPhoto from '../components/meal/ReplaceMealPhoto'
import { extraIdsToSave, extraOptions, isRiceDish, type ExtraOptions } from '../components/meal/mealExtras'
import { servingText } from '../components/meal/mealFormat'
import { fromCandidate, fromFood, isFoodNotFound, saveState, searchMissingText, selectedChoice, showSaveArea, updateBody, type Choice } from '../components/meal/mealPick'
import { dayFromState, mealListPath, mealToday } from '../components/meal/mealDays'
import { nextInQueuePath, queueFromState, removeFromQueue, saveLabel, type MealQueue } from '../components/meal/mealQueue'
import MealSlotChips from '../components/meal/MealSlotChips'
import { afterSavePath, slotOf, type Slot } from '../components/meal/mealSlots'
import { useSlotClock } from '../components/meal/slotClock'
import '../components/meal/meal.css'
import MealLoadError from '../components/meal/MealLoadError'

const SLOW_WAIT_MS = 15_000

// 사진을 바꾸면 주소의 식단 번호만 바뀜 → key로 새로 그려서 앞 식단에서 고르던 음식과 인분이 남지 않게
export default function MealPickPage() {
  const { id } = useParams()
  return <MealPick key={id} id={id} />
}

function MealPick({ id }: { id: string | undefined }) {
  const mealId = Number(id)
  const navigate = useNavigate()
  const location = useLocation()

  const [meal, setMeal] = useState<MealDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  // 사용자가 직접 바꾼 값만 따로 저장. 안 바꿨으면 서버 값(저장된 음식·인분)을 그대로 씀
  const [userChoice, setUserChoice] = useState<Choice | null>(null)
  const [userPortion, setUserPortion] = useState<Portion | null>(null)
  const [userExtraIds, setUserExtraIds] = useState<number[] | null>(null) // 같이 먹은 밥과 반찬
  const [userSlot, setUserSlot] = useState<Slot | null>(null)
  const slotClock = useSlotClock() // 아직 안 온 끼니를 막는 기준. 보낼 시각은 저장할 때 다시 계산
  const [extras, setExtras] = useState<ExtraOptions | null>(null) // 고를 수 있는 밥과 반찬. 못 불러오면 칸을 숨김
  const [searching, setSearching] = useState(false)
  // 음식 검색 API(10-8)가 서버에 아직 없음 → 검색창을 닫고 검색 링크 자리에 준비 중 안내
  const [searchMissing, setSearchMissing] = useState(false)
  const searchMissingRef = useRef<HTMLParagraphElement>(null)
  const [busy, setBusy] = useState(false)
  const [replacing, setReplacing] = useState(false) // 사진을 바꾸는 중
  const [deleting, setDeleting] = useState(false) // 기록을 지우는 중
  const [actionError, setActionError] = useState<string | null>(null)
  // 저장을 기다리는 동안 화면을 떠났으면 결과 화면으로 끌고 가지 않음 (#552 CodeRabbit)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const load = useCallback(async () => {
    try {
      setMeal(await mealsApi.getMeal(mealId))
      setLoadError(null)
    } catch (err) {
      setLoadError(err instanceof MealApiError ? err.message : '식단을 불러오지 못했어요.')
    } finally {
      setLoading(false)
    }
  }, [mealId])

  const [attempt, setAttempt] = useState(0) // 다시 시도. effect로 불러야 다른 식단으로 옮겼을 때 늦은 응답을 버림

  // 첫 조회: effect 안에서 setState를 바로 부르지 않고 Promise 콜백에서 부름 (react-hooks/set-state-in-effect)
  useEffect(() => {
    let ignore = false
    mealsApi
      .getMeal(mealId)
      .then((res) => {
        if (ignore) return
        setMeal(res)
        setLoadError(null)
      })
      .catch((err) => {
        if (!ignore) setLoadError(err instanceof MealApiError ? err.message : '식단을 불러오지 못했어요.')
      })
      .finally(() => {
        if (!ignore) setLoading(false)
      })
    return () => {
      ignore = true
    }
  }, [mealId, attempt])

  // 분석 중이면 분류 완료 알림(api.md 10-2 → 12-6 task 이벤트)을 받고 10-4를 다시 조회.
  // SSE 연결 전·끊긴 사이에 끝나면 이벤트를 놓칠 수 있어서, 10초마다 한 번은 직접 확인함.
  const waiting = meal?.status === 'PENDING' || meal?.status === 'PROCESSING'
  useEffect(() => {
    if (!waiting) return
    const off = mealsApi.subscribeTasks((event) => {
      if (event.target_id === mealId) void load()
    })
    const timer = setInterval(() => void load(), 10_000) // SSE를 놓쳤을 때 예비 조회
    return () => {
      off()
      clearInterval(timer)
    }
  }, [waiting, mealId, load])

  // 15초 넘게 기다리면 문구만 바꿈 (실패 기준 아님). 다시 분석하면 새로 셈
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    if (!waiting) return
    const timer = setTimeout(() => setSlow(true), SLOW_WAIT_MS)
    return () => {
      clearTimeout(timer)
      setSlow(false)
    }
  }, [waiting])

  // 옛 서버 응답(extra_foods가 없음)이면 골라도 저장되지 않으므로 칸을 보이지 않음 (화면이 먼저 배포된 경우)
  const canPickExtras = meal?.extra_foods !== undefined
  // 식단과 같이 불러옴 → 칸이 늦게 끼어들어 저장 버튼이 밀리지 않게
  useEffect(() => {
    let ignore = false
    mealsApi
      .listFoods()
      .then((foods) => {
        if (!ignore) setExtras(extraOptions(foods))
      })
      .catch(() => {}) // 안 골라도 저장할 수 있어 오류를 보이지 않음
    return () => {
      ignore = true
    }
  }, [])

  const handleSearchMissing = useCallback(() => {
    setSearchMissing(true)
    setSearching(false)
  }, [])

  // 입력하던 검색창이 사라지므로 포커스를 안내로 옮김 (화면 읽기도 안내를 읽음)
  useEffect(() => {
    if (searchMissing) searchMissingRef.current?.focus()
  }, [searchMissing])

  // 이 식단의 날짜 목록으로. 아직 못 불러왔으면 목록에서 보던 날짜, 그것도 없으면 오늘
  const day = meal?.eaten_at ?? dayFromState(location.state)
  const listPath = mealListPath(day, mealToday())
  const queue = queueFromState(location.state, mealId)

  function goBack() {
    navigate(listPath)
  }

  // replace: 차례 중 어디서 뒤로 가도 앞 사진이 아니라 식단 목록으로
  function goNext(current: MealQueue, mealIds = current.mealIds) {
    navigate(nextInQueuePath(current, listPath), { replace: true, state: { day, queue: mealIds } })
  }

  async function handleRetry() {
    setBusy(true)
    setActionError(null)
    try {
      await mealsApi.retryMeal(mealId)
    } catch (err) {
      // 429(3번 초과) · 409(상태 아님) · 503(큐 실패): 안내만 하고 최신 상태를 다시 받음
      setActionError(err instanceof MealApiError ? err.message : '다시 분석하지 못했어요.')
    } finally {
      await load()
      setBusy(false)
    }
  }

  const extraIds = userExtraIds ?? (meal?.extra_foods ?? []).map((extra) => extra.food_id)

  async function handleSave(choice: Choice, portion: number, eatenAt: string) {
    setBusy(true)
    setActionError(null)
    try {
      const extraFoodIds = extraIdsToSave(extraIds, choice.label, extras, meal?.extra_foods)
      const body = updateBody({ foodId: choice.food_id, portion: portion as Portion, extraFoodIds, slot: userSlot, eatenAt, now: new Date() })
      await mealsApi.updateMeal(mealId, body)
      if (!mounted.current) return
      if (queue) goNext(queue)
      else navigate(afterSavePath(mealId), { replace: true, state: { day } }) // 결과에서 뒤로 가면 고르기가 또 나오지 않고 목록으로 (12/21 현지 QA)
    } catch (err) {
      setActionError(err instanceof MealApiError ? err.message : '저장하지 못했어요. 잠시 후 다시 시도해 주세요.')
      if (err instanceof MealApiError && err.status === 409) void load() // 아직 분석 중
    } finally {
      setBusy(false)
    }
  }

  // 다음 사진으로 넘어온 것을 화면 읽기가 알 수 있게 순서로 포커스를 옮김 (누른 버튼은 사라짐)
  const queueCountRef = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    queueCountRef.current?.focus({ preventScroll: true })
  }, [])

  // 여러 장 중 일부만 올렸을 때 식단 탭이 넘긴 안내
  const uploadNotice = (location.state as { uploadNotice?: string | null } | null)?.uploadNotice
  // 불러오지 못한 사진(다른 기기에서 지움)에서도 안내를 보고 다음으로 갈 수 있게 두 화면에 같이 둠
  const queueBar = queue && (
    <div className="meal-queue">
      <p ref={queueCountRef} className="meal-queue__count" tabIndex={-1}>
        사진 {queue.mealIds.length}장 중 {queue.position}번째
      </p>
      <button type="button" className="meal-queue__skip" onClick={() => goNext(queue)} disabled={busy || replacing || deleting}>
        나중에 고르기
      </button>
    </div>
  )
  const uploadNoticeText = uploadNotice && (
    <p className="meal-status meal-status--error meal-upload-notice" role="alert">
      {uploadNotice}
    </p>
  )

  // ───── 불러오기 전·실패 ─────
  // 지우거나 사진을 바꾸는 중에 예비 조회가 404여도 오류 화면으로 바꾸지 않음 → 버튼이 사라지면 끝난 뒤 다음으로 못 넘어감
  const hasLoadError = loadError !== null && !replacing && !deleting
  if (!Number.isInteger(mealId) || hasLoadError || !meal) {
    return (
      <div className="meal-screen">
        <TopBar title="음식 고르기" onBack={goBack} />
        <div className="meal-screen__body">
          {queueBar}
          {uploadNoticeText}
          {loading && !loadError && Number.isInteger(mealId) ? (
            <Skeleton card label="식단을 불러오고 있어요." lines={[45, 90, 90, 90]} />
          ) : (
            <MealLoadError
              message={loadError}
              onRetry={Number.isInteger(mealId) ? () => { setLoading(true); setLoadError(null); setAttempt((count) => count + 1) } : undefined}
              onList={goBack}
            />
          )}
        </div>
      </div>
    )
  }

  // ───── 선택 상태 계산 ─────
  const candidates = meal.candidates ?? []
  const selected = selectedChoice(userChoice, meal)
  const portion = userPortion ?? meal.portion
  const isExtra = selected !== null && !candidates.some((c) => c.food_id === selected.food_id)
  const retry = retryState(meal)
  const save = saveState({ searching, hasChoice: selected !== null })

  const foodNotFound = isFoodNotFound(meal, selected !== null)

  const showPicker = meal.status === 'COMPLETED' || meal.status === 'FAILED'

  return (
    <div className="meal-screen">
      <TopBar title="음식 고르기" onBack={goBack} />

      <div className="meal-screen__body">
        {queueBar}
        {uploadNoticeText}
        <MealPhoto key={meal.id} src={meal.image_url} onExpired={() => void load()} scanning={waiting} />
        {/* 음식을 저장한 뒤에는 저장한 기록이 지워지지 않게 숨김 */}
        {!meal.food && <ReplaceMealPhoto meal={meal} slot={userSlot} disabled={busy || deleting} queue={queue} onBusyChange={setReplacing} />}
        {(location.state as { oldMealLeft?: boolean } | null)?.oldMealLeft && (
          <p className="meal-status" role="status">
            바꾸기 전 기록을 지우지 못했어요. 식단 목록에서 지워 주세요.
          </p>
        )}

        {/* 분석 중 (PENDING·PROCESSING): 진행률이 없어서 퍼센트·단계 없이 문구와 빈 후보 자리만 */}
        {waiting && (
          <>
            <h2 className="meal-section meal-scan-title" role="status">
              {slow ? '예상보다 분석이 길어지고 있어요' : '사진 속 음식을 찾고 있어요'}
              <span className="meal-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
            </h2>
            <div className="meal-candidates" aria-busy="true">
              {[46, 34, 54].map((w) => (
                <div key={w} className="meal-skeleton" aria-hidden="true">
                  <span className="meal-skeleton__bar" style={{ width: `${w}%` }} />
                  <span className="meal-skeleton__bar meal-skeleton__bar--detail" />
                </div>
              ))}
            </div>
          </>
        )}

        {/* 분석 실패 (C-02) */}
        {retry && (
          <div className="meal-wait">
            <p className="meal-wait__title">사진을 분석하지 못했어요</p>
            <p className="meal-wait__desc">{retryMessage(retry, searchMissing)}</p>
            {retry === 'RETRY' && (
              <Button variant="secondary" fullWidth className="meal-mt-16" onClick={handleRetry} loading={busy} disabled={replacing || deleting}>
                {busy ? '다시 분석하는 중이에요' : '다시 분석하기'}
              </Button>
            )}
          </div>
        )}

        {/* 음식 사진이 아닌 것 같음 (12/23 팀 회의). 잘못 볼 수 있어 막지 않고 직접 검색으로 이어 줌 */}
        {foodNotFound && (
          <div className="meal-wait" role="status">
            <p className="meal-wait__title">사진에서 음식을 찾지 못했어요</p>
            <p className="meal-wait__desc">
              {!searchMissing && '음식 사진이 맞다면 직접 검색해 주세요. '}
              잘못 올린 사진이면 다른 사진으로 바꿀 수 있어요.
            </p>
          </div>
        )}

        {/* 후보 5개 */}
        {meal.status === 'COMPLETED' && !meal.is_food_suspect && (
          <>
            <h2 className="meal-section">사진과 가장 비슷한 음식을 골라 주세요</h2>
            {/* 58가지 = 분류 모델이 아는 음식 수 (api.md 10장). 모델에 음식을 더하면 같이 고침 */}
            <p className="meal-section__desc">
              AI가 고른 후보예요. 가능성 높은 순서예요.
              <br />
              AI는 58가지 음식을 알아봐요.
              {!searchMissing && (
                <>
                  <br />
                  맞는 게 없으면 직접 검색해 주세요.
                </>
              )}
            </p>
          </>
        )}

        {showPicker && !foodNotFound && (
          <div className="meal-candidates" role="radiogroup" aria-label="음식 후보">
            {isExtra && selected && (
              <CandidateCard
                label={selected.label}
                detail={servingText(selected.serving_size, selected.serving_unit, selected.kcal)}
                selected
                tag="직접 고른 음식"
                onSelect={() => setSearching(false)}
              />
            )}
            {candidates.map((c) => (
              <CandidateCard
                key={c.food_id}
                label={c.model_label}
                detail={servingText(c.serving_size, c.serving_unit, c.kcal)}
                selected={selected?.food_id === c.food_id}
                onSelect={() => {
                  setUserChoice(fromCandidate(c))
                  setSearching(false) // 검색 중에 후보를 누르면 검색을 닫고 그 후보로
                }}
              />
            ))}
          </div>
        )}

        {/* 직접 검색 (10-8) */}
        {showPicker &&
          (searching ? (
            <FoodSearch
              onSelect={(f) => {
                setUserChoice(fromFood(f))
                setSearching(false)
              }}
              onClose={() => setSearching(false)}
              onUnavailable={handleSearchMissing}
            />
          ) : searchMissing ? (
            <p ref={searchMissingRef} className="meal-status" tabIndex={-1}>
              {searchMissingText(candidates.length)}
            </p>
          ) : (
            <FoodSearchButton
              lead={meal.status === 'FAILED' || foodNotFound ? undefined : '찾는 음식이 없나요?'}
              label={retry === 'PICKED' ? '다른 음식 고르기' : meal.status === 'FAILED' ? '직접 고르기' : '직접 검색하기'}
              onClick={() => setSearching(true)}
            />
          ))}

        {/* 인분 + 저장 */}
        {showPicker && showSaveArea({ hasChoice: selected !== null, candidateCount: candidates.length }) && (
          <>
            <h2 className="meal-section">얼마나 드셨어요?</h2>
            <PortionChips value={portion} onChange={setUserPortion} />
            {canPickExtras && extras && (
              <ExtraFoods
                options={extras}
                value={extraIds}
                hideRice={selected !== null && isRiceDish(selected.label)}
                disabled={busy || replacing || deleting}
                onChange={setUserExtraIds}
              />
            )}
            <MealSlotChips
              value={userSlot ?? slotOf(meal.eaten_at)}
              eatenAt={meal.eaten_at}
              now={slotClock}
              disabled={busy || replacing || deleting}
              onChange={setUserSlot}
            />
            <Button
              fullWidth
              className="meal-mt-24"
              onClick={() => selected && handleSave(selected, portion, meal.eaten_at)}
              loading={busy}
              disabled={save.disabled || replacing || deleting}
              aria-describedby={save.hint ? 'meal-save-hint' : undefined}
            >
              {busy ? '저장하고 있어요' : saveLabel(queue)}
            </Button>
            {save.hint && (
              <p id="meal-save-hint" className="meal-status" role="status">
                {save.hint}
              </p>
            )}
          </>
        )}

        {actionError && (
          <p className="meal-status meal-status--error" role="alert">
            {actionError}
          </p>
        )}

        <MedicalNotice />
        <DeleteMealButton
          mealId={mealId}
          listPath={listPath}
          onDeleted={queue ? () => goNext(queue, removeFromQueue(queue.mealIds, mealId)) : undefined}
          disabled={busy || replacing}
          onBusyChange={setDeleting}
        />
      </div>
    </div>
  )
}
