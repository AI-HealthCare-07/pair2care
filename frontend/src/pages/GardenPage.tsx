import { useEffect, useState } from 'react'
import { preload } from 'react-dom'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { hasServerDetail } from '../api/client'
import { checkChallenge } from '../api/challenges'
import { buyPet, CrisisNameError, namePet, placePet, readMyGarden, waterTree, type MyGarden } from '../api/gardens'
import { fetchGardenWeather, gardenRegions, gardenWeatherLabels, type GardenRegion, type GardenWeatherScene } from '../api/gardenWeather'
import type { CrisisNotice } from '../api/crisisNotice'
import CrisisNoticeCard from '../components/common/CrisisNoticeCard'
import Select from '../components/common/Select'
import TopBar from '../components/common/TopBar'
import { DropIcon, GameIcon } from '../components/common/UiIcons'
import GardenTree from '../components/garden/GardenTree'
import MyPets from '../components/garden/MyPets'
import PartnerGardenCard from '../components/garden/PartnerGardenCard'
import PetPicture from '../components/garden/PetPicture'
import { useGardenWalk } from '../components/garden/useGardenWalk'
import { usePartnerGardens } from '../components/garden/usePartnerGardens'
import { useServerValue } from '../components/garden/useServerValue'
import { gardenPets, gardenStages } from '../components/games/gardenRewards'
import './garden.css'

const regionOptions = gardenRegions.map((item) => ({ value: item, label: item }))

function GardenWallet({ defaultRegion }: { defaultRegion: string | null }) {
  const { value: garden, hasFailed: hasGardenFailed, reload: reloadGarden, show: showGarden } = useServerValue(readMyGarden)
  const [refresh, setRefresh] = useState(0)
  const loadedWalk = useGardenWalk(refresh)
  const { gardens: partnerGardens, hasFailed: hasPartnerFailed, reload: reloadPartners, showFruit } = usePartnerGardens()
  const [pending, setPending] = useState(false)
  const [watering, setWatering] = useState(false) // 토닥이가 물 주는 중
  const [message, setMessage] = useState<{ place: 'tree' | 'pets' | 'shop'; text: string; crisis?: CrisisNotice } | null>(null)
  const [region, setRegion] = useState<GardenRegion | ''>(() => gardenRegions.find((item) => item === defaultRegion) ?? '')
  const [weather, setWeather] = useState<{ region: GardenRegion; scene: GardenWeatherScene | null } | null>(null)
  const currentWeather = weather?.region === region ? weather : null
  const scene = currentWeather?.scene ?? null

  preload('/garden/todak-water.webp', { as: 'image' }) // 처음 물 줄 때 물방울만 먼저 보이지 않게

  useEffect(() => {
    if (!watering) return
    const timer = window.setTimeout(() => setWatering(false), 3400) // gardenTree.css의 todak-arrive와 같은 시간
    return () => window.clearTimeout(timer)
  }, [watering])

  useEffect(() => {
    if (!region) return
    const controller = new AbortController()
    fetchGardenWeather(region, controller.signal)
      .then((result) => { if (!controller.signal.aborted) setWeather({ region, scene: result }) })
      .catch(() => { if (!controller.signal.aborted) setWeather({ region, scene: null }) })
    return () => controller.abort()
  }, [region])

  const challenge = loadedWalk === 'loading' || loadedWalk === 'error' ? null : loadedWalk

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

  async function act(place: 'tree' | 'pets' | 'shop', send: () => Promise<MyGarden>, success: string) {
    if (pending) return
    setPending(true)
    try {
      const next = await send()
      showGarden(next)
      if (place === 'tree') setWatering(true)
      if (next.stage !== garden?.stage) reloadPartners() // 다 자라면 비밀 열매가 열림
      setMessage({ place, text: success })
    } catch (problem) {
      setMessage({ place, text: hasServerDetail(problem) ? problem.message : '결과를 받지 못했어요. 나무와 물방울을 확인해 주세요.', crisis: problem instanceof CrisisNameError ? problem.notice : undefined })
      reloadGarden() // 다른 기기에서 먼저 썼거나, 저장은 됐는데 응답만 끊긴 경우
      reloadPartners()
    } finally {
      setPending(false)
    }
  }

  const petName = (pet: number) => garden?.pet_names[pet] ?? gardenPets[pet].name

  return (
    <main className="garden-page">
      <div className="garden-intro">
        <p>챌린지를 완료하면 이틀 뒤에 물방울을 받아요. 물방울로 나무를 키우고 미니게임도 할 수 있어요.</p>
        <div className="garden-toolbar">
          <span className="garden-wallet" aria-live="polite"><DropIcon size={18} /> 내 물방울 <strong>{garden ? `${garden.balance}개` : hasGardenFailed ? '못 불러옴' : '확인 중'}</strong></span>
          <Link className="garden-games" to="/games"><GameIcon size={18} /> 미니게임</Link>
        </div>
      </div>
      <div className="garden-grid">
        <section className="garden-card garden-card--mine" aria-labelledby="garden-mine">
          <div className="garden-card-head">
            <h2 id="garden-mine">내 나무</h2>
            {region && <small role="status">{scene ? gardenWeatherLabels[scene] : currentWeather ? '예보를 확인할 수 없어요.' : '예보를 불러오는 중이에요.'}</small>}
            <Select className="garden-region" aria-label="배경 날씨 지역" placeholder="지역 선택" value={region}
              options={region ? [{ value: '', label: '선택 안 함' }, ...regionOptions] : regionOptions}
              onChange={(value) => {
                setWeather(null)
                setRegion(gardenRegions.find((item) => item === value) ?? '')
              }} />
          </div>
          {garden && <GardenTree stage={garden.stage} pet={garden.pet ?? undefined} petName={garden.pet === null ? undefined : garden.pet_names[garden.pet]} scene={scene} watering={watering} />}
          <div className="garden-card-body">
            {!garden && (hasGardenFailed ? <>
              <p role="alert">내 정원을 불러오지 못했어요.</p>
              <div className="garden-actions"><button type="button" onClick={reloadGarden}>다시 불러오기</button></div>
            </> : <p role="status">내 정원을 불러오고 있어요.</p>)}
            {challenge ? <p>이번 주 걷기 <strong>{challenge.this_week.checked} / {challenge.this_week.target}회</strong></p>
              : <p>{loadedWalk === 'loading' ? '걷기 기록을 불러오고 있어요.'
                : loadedWalk === 'error' ? '걷기 기록을 불러오지 못했어요.'
                : '진행 중인 걷기 챌린지가 없어요.'}</p>}
            <div className="garden-actions">
              {challenge && <button type="button" disabled={pending || challenge.checked_today || challenge.decision_required}
                onClick={() => void checkWalk(challenge.id)}>
                {challenge.checked_today ? '오늘 걷기 완료' : '오늘 걷기 체크'}
              </button>}
              {loadedWalk === null && <Link className="garden-start" to="/challenges/new">챌린지 만들기</Link>}
              <button type="button" disabled={pending || watering || !garden || garden.balance < 1 || garden.stage === gardenStages.length - 1}
                onClick={() => void act('tree', waterTree, '토닥이가 나무에 물을 줬어요.')}>물 주기 (1개)</button>
            </div>
            <p className="garden-status" role="status">{watering ? '토닥이가 물을 주고 있어요.' : message?.place === 'tree' && message.text}</p>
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
      {garden && garden.pets.length > 0 && (
        <section className="garden-shop" aria-labelledby="garden-mypets-title">
          <h2 id="garden-mypets-title">내 펫 {garden.pets.length}</h2>
          <p className="garden-status" role="status">{message?.place === 'pets' && message.text}</p>
          {message?.crisis && <CrisisNoticeCard notice={message.crisis} />}
          <MyPets garden={garden} disabled={pending}
            onPlace={(pet) => void act('pets', () => placePet(pet), pet === null ? '펫이 정원에서 쉬러 갔어요.' : `${petName(pet)}, 나무 옆으로 왔어요.`)}
            onRename={(pet, name) => void act('pets', () => namePet(pet, name), '이름을 저장했어요.')} />
        </section>
      )}
      <section className="garden-shop" aria-labelledby="garden-shop-title">
        <h2 id="garden-shop-title">펫 상점</h2>
        <p className="garden-status" role="status">{message?.place === 'shop' && message.text}</p>
        {garden?.pets.length === gardenPets.length && <p>모든 펫과 함께하고 있어요.</p>}
        <div className="garden-pets">
          {gardenPets.map(({ name, cost }, index) => !garden?.pets.includes(index) && (
            <button key={name} type="button" disabled={pending || !garden || garden.balance < cost}
              onClick={() => void act('shop', () => buyPet(index), `${name}, 내 펫이 됐어요. 위에서 이름을 지어 주세요.`)}>
              <PetPicture pet={index} />
              <strong>{name}</strong><small>물방울 {cost}개</small>
            </button>
          ))}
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
      <TopBar title="우리 정원" onBack={() => key === 'default' ? navigate('/home', { replace: true }) : navigate(-1)} />
      {state.status === 'authed' && <GardenWallet key={state.me.id} defaultRegion={state.me.region} />}
    </div>
  )
}
