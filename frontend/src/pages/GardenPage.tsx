import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { checkChallenge } from '../api/challenges'
import { fetchGardenWeather, gardenRegions, gardenWeatherLabels, type GardenRegion, type GardenWeatherScene } from '../api/gardenWeather'
import TopBar from '../components/common/TopBar'
import { DropIcon } from '../components/common/UiIcons'
import GardenTree from '../components/garden/GardenTree'
import PartnerGardenCard from '../components/garden/PartnerGardenCard'
import { useGardenWalk } from '../components/garden/useGardenWalk'
import { usePartnerGardens } from '../components/garden/usePartnerGardens'
import { useShareGarden } from '../components/garden/useShareGarden'
import { gardenPets, gardenStages, gardenStageIndex, type GardenAction } from '../components/games/gardenRewards'
import { usePreviewRewards } from '../components/games/previewRewards'
import './garden.css'

function GardenWallet({ userId, defaultRegion }: { userId: number; defaultRegion: string | null }) {
  const { balance, garden, updateGarden } = usePreviewRewards(userId)
  const [refresh, setRefresh] = useState(0)
  const loadedWalk = useGardenWalk(updateGarden, refresh)
  const { gardens: partnerGardens, hasFailed: hasPartnerFailed, reload: reloadPartners, showFruit } = usePartnerGardens()
  const { hasFailed: hasShareFailed, retry: retryShare } = useShareGarden(userId, garden, reloadPartners)
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState<{ place: 'tree' | 'shop'; text: string } | null>(null)
  const [region, setRegion] = useState<GardenRegion | ''>(() => gardenRegions.find((item) => item === defaultRegion) ?? '')
  const [weather, setWeather] = useState<{ region: GardenRegion; scene: GardenWeatherScene | null } | null>(null)
  const currentWeather = weather?.region === region ? weather : null
  const scene = currentWeather?.scene ?? null

  useEffect(() => {
    if (!region) return
    const controller = new AbortController()
    fetchGardenWeather(region, controller.signal)
      .then((result) => { if (!controller.signal.aborted) setWeather({ region, scene: result }) })
      .catch(() => { if (!controller.signal.aborted) setWeather({ region, scene: null }) })
    return () => controller.abort()
  }, [region])

  const stage = gardenStageIndex(garden.water)
  const activePet = garden.activePet ?? undefined
  const challenge = loadedWalk === 'loading' || loadedWalk === 'error' ? null : loadedWalk
  // 취소했다 다시 체크하면 물방울을 또 받지 않음
  const willEarnDrop = challenge !== null && Math.min(challenge.this_week.checked + 1, challenge.this_week.target) > garden.walks

  async function checkWalk(challengeId: number) {
    if (pending) return
    setPending(true)
    try {
      await checkChallenge(challengeId)
      setMessage({ place: 'tree', text: '오늘 걷기를 체크했어요.' })
      setRefresh((count) => count + 1)
    } catch (problem) {
      setMessage({ place: 'tree', text: problem instanceof Error ? problem.message : '걷기를 체크하지 못했어요.' })
    } finally {
      setPending(false)
    }
  }

  async function act(action: GardenAction, success: string) {
    if (pending) return
    setPending(true)
    try {
      const text = await updateGarden(action) ? success : '지갑이 바뀌었어요. 잔액과 진행 상태를 확인해 주세요.'
      setMessage({ place: action.type === 'pet' ? 'shop' : 'tree', text })
    } finally {
      setPending(false)
    }
  }

  return (
    <main className="garden-page">
      <div className="garden-intro">
        <div><h1>우리 정원</h1><p>걷기 챌린지를 체크하면 물방울이 생겨요.<br />물방울로 나무를 키우고 미니게임도 할 수 있어요.</p></div>
        <span className="garden-wallet" aria-live="polite"><DropIcon size={18} /> 내 물방울 <strong>{balance}개</strong></span>
      </div>
      <div className="garden-toolbar">
        <Link to="/games">미니게임 열기</Link>
      </div>
      <div className="garden-weather">
        <label htmlFor="garden-region">배경 날씨 지역</label>
        <select id="garden-region" value={region} onChange={(event) => {
          setWeather(null)
          setRegion(gardenRegions.find((item) => item === event.target.value) ?? '')
        }}>
          <option value="">시도 선택</option>
          {gardenRegions.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
        {region && <small role="status">{scene ? gardenWeatherLabels[scene] : currentWeather ? '예보를 확인할 수 없어요.' : '예보를 불러오는 중이에요.'}</small>}
      </div>
      <div className="garden-grid">
        <section className="garden-card" aria-labelledby="garden-mine">
          <h2 id="garden-mine">내 나무</h2>
          <GardenTree stage={stage} pet={activePet} scene={scene} />
          <div className="garden-card-body">
            {challenge ? <p>이번 주 걷기 <strong>{challenge.this_week.checked} / {challenge.this_week.target}회</strong></p>
              : <p>{loadedWalk === 'loading' ? '걷기 기록을 불러오고 있어요.'
                : loadedWalk === 'error' ? '걷기 기록을 불러오지 못했어요.'
                : '진행 중인 걷기 챌린지가 없어요.'}</p>}
            <div className="garden-actions">
              {challenge && <button type="button" disabled={pending || challenge.checked_today || challenge.decision_required}
                onClick={() => void checkWalk(challenge.id)}>
                {challenge.checked_today ? '오늘 걷기 완료' : willEarnDrop ? '오늘 걷기 체크 (+1개)' : '오늘 걷기 체크'}
              </button>}
              {loadedWalk === null && <Link className="garden-start" to="/challenges/new">챌린지 만들기</Link>}
              <button type="button" disabled={pending || balance < 1 || stage === gardenStages.length - 1}
                onClick={() => void act({ type: 'water' }, '나무에 물을 줬어요.')}>물 주기 (1개)</button>
            </div>
            <p className="garden-status" role="status">{message?.place === 'tree' && message.text}</p>
            {hasShareFailed && <>
              <p role="alert">나무를 저장하지 못했어요.<br />다시 저장해야 짝꿍에게 보여요.</p>
              <div className="garden-actions"><button type="button" onClick={retryShare}>다시 저장</button></div>
            </>}
            <small>{gardenStages.map(({ name }) => name).join(' → ')}</small>
          </div>
        </section>
        {partnerGardens?.map((partner) => (
          <PartnerGardenCard key={partner.user_id} partner={partner}
            onSaved={(fruit) => showFruit(partner.user_id, fruit)} onFail={reloadPartners} />
        ))}
        {!partnerGardens && hasPartnerFailed && (
          <section className="garden-card" aria-labelledby="garden-partner-failed">
            <h2 id="garden-partner-failed">짝꿍 정원</h2>
            <div className="garden-card-body">
              <p role="alert">짝꿍 정원을 불러오지 못했어요.</p>
              <div className="garden-actions"><button type="button" onClick={reloadPartners}>다시 불러오기</button></div>
            </div>
          </section>
        )}
        {partnerGardens?.length === 0 && (
          <section className="garden-card" aria-labelledby="garden-no-partner">
            <h2 id="garden-no-partner">비밀 열매</h2>
            <div className="garden-card-body">
              <p>짝꿍을 맺으면 나무에 선물이나 벌칙을 숨길 수 있어요.</p>
              <Link className="garden-start" to="/pairs">짝꿍 맺기</Link>
            </div>
          </section>
        )}
      </div>
      <section className="garden-shop" aria-labelledby="garden-shop-title">
        <h2 id="garden-shop-title">펫 상점</h2>
        <p className="garden-status" role="status">{message?.place === 'shop' && message.text}</p>
        <div className="garden-pets">
          {gardenPets.map(({ name, cost }, index) => {
            const owned = garden.pets.includes(index)
            const active = garden.activePet === index
            return <button key={name} type="button" disabled={pending || (!owned && balance < cost)}
              aria-pressed={owned ? active : undefined}
              onClick={() => void act({ type: 'pet', pet: index, isPurchase: !owned },
                owned ? (active ? `${name} 펫을 정원에서 뺐어요.` : `${name} 펫을 나무 옆에 뒀어요.`) : `${name} 펫을 구매했어요.`)}>
              <span className="garden-pet-picture" style={{ backgroundPositionX: `${index / (gardenPets.length - 1) * 100}%` }} aria-hidden="true" />
              <strong>{name}</strong><small>{active ? '함께 있는 중' : owned ? '나무 옆에 두기' : `물방울 ${cost}개`}</small>
            </button>
          })}
        </div>
      </section>
      {scene && <small>날씨 정보는 기상청 단기예보에서 제공해요.</small>}
    </main>
  )
}

export default function GardenPage() {
  const { state } = useAuth()
  const navigate = useNavigate()
  const { key } = useLocation()
  return (
    <div className="garden-screen">
      <TopBar title="정원" onBack={() => key === 'default' ? navigate('/home', { replace: true }) : navigate(-1)} />
      {state.status === 'authed' && <GardenWallet key={state.me.id} userId={state.me.id} defaultRegion={state.me.region} />}
    </div>
  )
}
