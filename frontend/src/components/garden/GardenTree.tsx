import type { GardenWeatherScene } from '../../api/gardenWeather'
import { gardenPets, gardenStages } from '../games/gardenRewards'
import './gardenTree.css'

interface TreeProps {
  stage: number
  pet?: number
  scene: GardenWeatherScene | null
  watering?: boolean
  showStage?: boolean
}

export default function GardenTree({ stage, pet, scene, watering, showStage = true }: TreeProps) {
  return (
    <div className="garden-landscape" data-scene={scene ?? undefined}>
      <span className="garden-plant" data-art={stage} aria-hidden="true" />
      {pet !== undefined && <span className="garden-animal" data-art={pet + 6} role="img" aria-label={gardenPets[pet].name} />}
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
