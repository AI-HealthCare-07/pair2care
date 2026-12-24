// frontend/src/components/garden/MyPets.tsx
// S-29 내 펫 : 산 펫만 모아 이름을 짓고, 나무 옆에 두거나 뺌 (api.md 8-14)
import type { MyGarden } from '../../api/gardens'
import Input from '../common/Input'
import { useConfirm } from '../common/useConfirm'
import { gardenPets } from '../games/gardenRewards'
import PetPicture from './PetPicture'

const NAME_MAX = 10 // 서버 PetNameRequest와 같게

export default function MyPets({ garden, disabled, onPlace, onRename }: {
  garden: MyGarden
  disabled: boolean
  onPlace: (pet: number | null) => void
  onRename: (pet: number, name: string) => void
}) {
  const [ask, dialog] = useConfirm()

  async function rename(pet: number) {
    const before = garden.pet_names[pet] ?? ''
    let name = before
    const ok = await ask({
      message: `이름을 지어 주시겠어요? ${NAME_MAX}자까지 쓸 수 있고, 나무 옆에 두면 짝꿍에게도 보여요. 비우면 원래 이름(${gardenPets[pet].name})으로 돌아가요.`,
      confirmLabel: '저장',
      content: (
        <div className="garden-pet-name">
          <PetPicture pet={pet} />
          <Input label="펫 이름" hideLabel maxLength={NAME_MAX} autoComplete="off" placeholder={gardenPets[pet].name}
            defaultValue={before} onChange={(event) => { name = event.target.value }} />
        </div>
      ),
    })
    if (ok && name.trim() !== before) onRename(pet, name.trim())
  }

  return (
    <>
      <ul className="garden-mypets">
        {garden.pets.map((pet) => {
          const kind = gardenPets[pet].name
          const name = garden.pet_names[pet]
          const isPlaced = garden.pet === pet
          return (
            <li key={pet} className={isPlaced ? 'is-placed' : undefined}>
              <PetPicture pet={pet} />
              <div className="garden-mypets__info">
                <button type="button" className="garden-mypets__name" disabled={disabled} aria-label={`${name ?? kind} 이름 바꾸기`} onClick={() => void rename(pet)}>
                  <strong>{name ?? kind}</strong>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M4 20h4L19 9l-4-4L4 16v4z" />
                    <path d="M13.5 6.5l4 4" />
                  </svg>
                </button>
                <div className="garden-mypets__row">
                  <small>{name ? kind : '이름 짓기'}</small>
                  <button type="button" className="garden-mypets__place" disabled={disabled} aria-pressed={isPlaced} onClick={() => onPlace(isPlaced ? null : pet)}>
                    {isPlaced ? '함께 있는 중' : '나무 옆에 두기'}
                  </button>
                </div>
              </div>
            </li>
          )
        })}
      </ul>
      {dialog}
    </>
  )
}
