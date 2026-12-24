import type { GardenWeatherScene } from '../../api/gardenWeather'
import { gardenPets, gardenStages } from '../games/gardenRewards'
import './gardenTree.css'

interface TreeProps {
  stage: number
  pet?: number
  petName?: string // 지은 이름. 있으면 펫 위에 이름표를 띄움
  scene: GardenWeatherScene | null
  watering?: boolean
  showStage?: boolean
}

function PawIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" aria-hidden="true">
      <ellipse cx="4.5" cy="11" rx="2.4" ry="3" /><ellipse cx="9.5" cy="6" rx="2.5" ry="3.2" />
      <ellipse cx="14.5" cy="6" rx="2.5" ry="3.2" /><ellipse cx="19.5" cy="11" rx="2.4" ry="3" />
      <path d="M12 11.5c-3.2 0-6 3.2-6 6 0 2 1.4 3 3 3 1.2 0 2-.6 3-.6s1.8.6 3 .6c1.6 0 3-1 3-3 0-2.8-2.8-6-6-6z" />
    </svg>
  )
}

export default function GardenTree({ stage, pet, petName, scene, watering, showStage = true }: TreeProps) {
  return (
    <div className="garden-landscape" data-scene={scene ?? undefined}>
      <span className="garden-plant" data-art={stage} aria-hidden="true" />
      {/* key : 이름표가 생기거나 펫이 바뀌면 둘을 같이 새로 그려 움직임이 어긋나지 않게 (글자 뒤집힘) */}
      {pet !== undefined && <span key={`${pet}-${Boolean(petName)}`} className="garden-animal" data-art={pet + 6} role="img" aria-label={petName ? `${gardenPets[pet].name} ${petName}` : gardenPets[pet].name}>
        {petName && <span className="garden-pet-tag"><PawIcon /><span>{petName}</span></span>}
      </span>}
      {watering && (
        <span className="todak-pour" aria-hidden="true">
          <img src="/garden/todak-water.webp" alt="" />
          <span className="todak-stream"><i /><i /><i /></span>
        </span>
      )}
      {showStage && <span className="garden-stage">{gardenStages[stage].name}</span>}
    </div>
  )
}
