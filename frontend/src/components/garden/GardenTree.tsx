import type { GardenWeatherScene } from '../../api/gardenWeather'
import { gardenPets, gardenStages } from '../games/gardenRewards'
import './gardenTree.css'

interface TreeProps {
  stage: number
  pet?: number
  scene: GardenWeatherScene | null
  showStage?: boolean
}

export default function GardenTree({ stage, pet, scene, showStage = true }: TreeProps) {
  return (
    <div className="garden-landscape" data-scene={scene ?? undefined}>
      <span className="garden-plant" data-art={stage} aria-hidden="true" />
      {pet !== undefined && <span className="garden-animal" data-art={pet + 6} role="img" aria-label={gardenPets[pet].name} />}
      {showStage && <span className="garden-stage">{gardenStages[stage].name}</span>}
    </div>
  )
}
