import { Link } from 'react-router-dom'
import { readMyGarden } from '../../api/gardens'
import { DropIcon } from '../common/UiIcons'
import GardenTree from '../garden/GardenTree'
import { useGardenWalk } from '../garden/useGardenWalk'
import { usePartnerGardens } from '../garden/usePartnerGardens'
import { useServerValue } from '../garden/useServerValue'

export default function HomeGardenCard({ refreshKey }: { refreshKey: number }) {
  const { value: garden, hasFailed } = useServerValue(readMyGarden)
  const walk = useGardenWalk(refreshKey)
  const partner = usePartnerGardens().gardens?.find(({ stage }) => stage !== null) // 여러 명이면 최근에 맺은 짝꿍, 나머지는 정원에서
  const mine = garden ? <GardenTree stage={garden.stage} pet={garden.pet ?? undefined} scene={null} />
    : <p className="home-garden__wait" role="status">{hasFailed ? '내 정원을 불러오지 못했어요.' : '내 정원을 불러오고 있어요.'}</p>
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
        <p>
          {walk === 'loading' ? '걷기 기록을 불러오고 있어요.'
            : walk === 'error' ? '걷기 기록을 불러오지 못했어요.'
            : walk ? <>이번 주 걷기 <strong>{walk.this_week.checked} / {walk.this_week.target}회</strong></>
            : '챌린지를 실천하고 물방울을 모아요.'}
        </p>
        <Link className="home-garden__link" to="/garden">정원 열기</Link>
      </div>
    </section>
  )
}
