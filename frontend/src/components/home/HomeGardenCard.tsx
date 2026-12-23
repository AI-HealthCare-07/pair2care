import { Link } from 'react-router-dom'
import { DropIcon } from '../common/UiIcons'
import GardenTree from '../garden/GardenTree'
import { useGardenWalk } from '../garden/useGardenWalk'
import { gardenStageIndex } from '../games/gardenRewards'
import { usePreviewRewards } from '../games/previewRewards'

export default function HomeGardenCard({ userId, refreshKey }: { userId: number; refreshKey: number }) {
  const { balance, garden, updateGarden } = usePreviewRewards(userId)
  const walk = useGardenWalk(updateGarden, refreshKey)
  return (
    <section className="home-garden" aria-labelledby="home-garden-title">
      <div className="home-garden__header">
        <h2 id="home-garden-title">우리 정원</h2>
        <span className="home-garden__balance" aria-live="polite"><DropIcon size={17} /> 물방울 {balance}개</span>
      </div>
      <GardenTree stage={gardenStageIndex(garden.water)} pet={garden.activePet ?? undefined} scene={null} />
      <div className="home-garden__footer">
        <p>
          {walk === 'loading' ? '걷기 기록을 불러오고 있어요.'
            : walk === 'error' ? '걷기 기록을 불러오지 못했어요.'
            : walk ? <>이번 주 걷기 <strong>{walk.challenge.this_week.checked} / {walk.challenge.this_week.target}회</strong></>
            : '걷기 챌린지로 물방울을 모아요.'}
        </p>
        <Link className="home-garden__link" to="/garden">정원 열기</Link>
      </div>
    </section>
  )
}
