import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { hasServerDetail } from '../../api/client'
import { readMyGarden, waterTree } from '../../api/gardens'
import { DropIcon } from '../common/UiIcons'
import { gardenStages } from '../games/gardenRewards'
import GardenTree from '../garden/GardenTree'
import type { useGardenWalk } from '../garden/useGardenWalk'
import { usePartnerGardens } from '../garden/usePartnerGardens'
import { useServerValue } from '../garden/useServerValue'
import { useWatering } from '../garden/useWatering'

const MESSAGE_MS = 5000 // 실패 안내를 보여 주는 시간. 지나면 걷기 기록이 다시 보임 (#702 현지 님)

export default function HomeGardenCard({ walk }: { walk: ReturnType<typeof useGardenWalk>['walk'] }) {
  const { value: garden, hasFailed, reload, show } = useServerValue(readMyGarden)
  const { watering, start } = useWatering()
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState('')
  const partner = usePartnerGardens().gardens?.find(({ stage }) => stage !== null) // 여러 명이면 최근에 맺은 짝꿍, 나머지는 정원에서
  const mine = garden ? <GardenTree stage={garden.stage} pet={garden.pet ?? undefined} scene={null} watering={watering} />
    : <p className="home-garden__wait" role="status">{hasFailed ? '내 정원을 불러오지 못했어요.' : '내 정원을 불러오고 있어요.'}</p>

  useEffect(() => {
    if (!message) return
    const timer = window.setTimeout(() => setMessage(''), MESSAGE_MS)
    return () => window.clearTimeout(timer)
  }, [message])

  async function water() {
    if (pending) return
    setPending(true)
    setMessage('') // 같은 안내가 또 나와도 시간을 처음부터 다시 셈
    try {
      show(await waterTree())
      start()
    } catch (problem) {
      setMessage(hasServerDetail(problem) ? problem.message : '결과를 받지 못했어요. 나무와 물방울을 확인해 주세요.')
      reload() // 다른 기기에서 먼저 썼거나, 저장은 됐는데 응답만 끊긴 경우
    } finally {
      setPending(false)
    }
  }

  return (
    <section className="home-garden" aria-labelledby="home-garden-title">
      <div className="home-garden__header">
        <h2 id="home-garden-title">우리 정원</h2>
        <span className="home-garden__balance" aria-live="polite"><DropIcon size={17} /> 물방울 {garden ? `${garden.balance}개` : hasFailed ? '못 불러옴' : '확인 중'}</span>
      </div>
      {partner ? (
        <div className="home-garden__trees">
          <figure>
            <figcaption>내 나무</figcaption>
            {mine}
          </figure>
          <figure>
            <figcaption>{partner.nickname}님의 나무</figcaption>
            <GardenTree stage={partner.stage ?? 0} pet={partner.pet ?? undefined} scene={null} />
          </figure>
        </div>
      ) : mine}
      <div className="home-garden__footer">
        <p role="status">
          {watering ? '토닥이가 물을 주고 있어요.' : message || (walk === 'loading' ? '걷기 기록을 불러오고 있어요.'
            : walk === 'error' ? '걷기 기록을 불러오지 못했어요.'
            : walk ? <>이번 주 걷기 <strong>{walk.this_week.checked} / {walk.this_week.target}회</strong></>
            : '챌린지를 실천하고 물방울을 모아요.')}
        </p>
        <div className="home-garden__actions">
          <button type="button" className="home-garden__link" disabled={pending || watering || !garden || garden.balance < 1 || garden.stage === gardenStages.length - 1}
            onClick={() => void water()}>물 주기 (1개)</button>
          <Link className="home-garden__link home-garden__link--quiet" to="/garden">정원 열기</Link>
        </div>
      </div>
    </section>
  )
}
