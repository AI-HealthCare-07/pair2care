import { gardenPets, gardenStages } from '../components/games/gardenRewards'
import { ApiError } from './client'
import type { MyGarden } from './gardens'

// 가짜 모드의 내 정원. 새로고침하면 처음으로 돌아감
export let demoGarden: MyGarden = { balance: 10, water: 0, stage: 0, pets: [], pet: null, pet_names: {} }

export function spendDemo(cost: number): number {
  if (demoGarden.balance < cost) throw new ApiError(409, '물방울이 모자라요.')
  demoGarden = { ...demoGarden, balance: demoGarden.balance - cost }
  return demoGarden.balance
}

export function waterDemo(): MyGarden {
  spendDemo(1)
  const water = demoGarden.water + 1
  demoGarden = { ...demoGarden, water, stage: gardenStages.filter((stage) => water >= stage.water).length - 1 }
  return demoGarden
}

export function buyDemoPet(pet: number): MyGarden {
  spendDemo(gardenPets[pet].cost)
  demoGarden = { ...demoGarden, pets: [...demoGarden.pets, pet] }
  return demoGarden
}

export function placeDemoPet(pet: number | null): MyGarden {
  demoGarden = { ...demoGarden, pet }
  return demoGarden
}

export function nameDemoPet(pet: number, name: string): MyGarden {
  const pet_names: Record<string, string> = { ...demoGarden.pet_names, [pet]: name.trim() }
  if (!pet_names[pet]) delete pet_names[pet]
  demoGarden = { ...demoGarden, pet_names }
  return demoGarden
}
