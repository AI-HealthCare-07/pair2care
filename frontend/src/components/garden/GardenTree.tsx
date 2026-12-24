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

export default function GardenTree({ stage, pet, petName, scene, watering, showStage = true }: TreeProps) {
  return (
    <div className="garden-landscape" data-scene={scene ?? undefined}>
      <span className="garden-plant" data-art={stage} aria-hidden="true" />
      {pet !== undefined && <span className="garden-animal" data-art={pet + 6} role="img" aria-label={petName ? `${gardenPets[pet].name} ${petName}` : gardenPets[pet].name}>
        {petName && <span className="garden-pet-tag">{petName}</span>}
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
