import { gardenPets } from '../games/gardenRewards'

/** 펫 그림 한 칸 (pets.webp, gardenPets 순서). 이름은 옆 글자가 읽어 줌 */
export default function PetPicture({ pet }: { pet: number }) {
  return <span className="garden-pet-picture" style={{ backgroundPositionX: `${pet / (gardenPets.length - 1) * 100}%` }} aria-hidden="true" />
}
