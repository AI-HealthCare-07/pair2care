import { useState } from 'react'
import { saveGardenFruit, type FruitMode, type GardenFruit, type PartnerGarden } from '../../api/gardens'
import { gardenPets, gardenSecrets, gardenStages } from '../games/gardenRewards'
import Select from '../common/Select'
import GardenTree from './GardenTree'

const modes: { mode: FruitMode; label: string }[] = [
  { mode: 'GIFT', label: '선물 버전' },
  { mode: 'PENALTY', label: '벌칙 버전' },
]

/** 짝꿍의 나무와 둘이 서로 숨긴 비밀 열매 (api.md 8-14, 8-15). onSaved : 저장한 열매 보여 주기, onFail : 짝꿍이 먼저 바꿨을 수 있어 다시 불러오기 */
export default function PartnerGardenCard({ partner, onSaved, onFail }: {
  partner: PartnerGarden
  onSaved: (fruit: GardenFruit) => void
  onFail: () => void
}) {
  const { user_id: partnerId, nickname, stage, pet, pet_name: petName, fruit } = partner
  const [isSaving, setIsSaving] = useState(false)
  const [message, setMessage] = useState('')
  const isGift = fruit.mode === 'GIFT'
  const kind = isGift ? '선물' : '벌칙'
  const secrets: readonly string[] = gardenSecrets[fruit.mode]

  async function save(mode: FruitMode, choice?: number) {
    if (isSaving) return
    setIsSaving(true)
    try {
      onSaved(await saveGardenFruit(partnerId, mode, choice))
      setMessage(choice === undefined ? '' : `${nickname}님에게 ${kind}을 숨겼어요.`)
    } catch (problem) {
      setMessage(problem instanceof Error ? problem.message : '비밀 열매를 저장하지 못했어요.')
      onFail()
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <section className="garden-card" aria-labelledby={`garden-partner-${partnerId}`}>
      <h2 id={`garden-partner-${partnerId}`}>{nickname}님의 정원</h2>
      {stage !== null && <GardenTree stage={stage} pet={pet ?? undefined} petName={petName ?? undefined} scene={null} />}
      <div className="garden-card-body">
        <p>{stage === null ? '아직 나무를 키우기 전이에요.'
          : <>{gardenStages[stage].name}{pet !== null && gardenPets[pet] && `, 함께 있는 펫 ${petName ? `${petName} (${gardenPets[pet].name})` : gardenPets[pet].name}`}</>}</p>
        <h3>비밀 열매</h3>
        <div className="garden-toggle" role="group" aria-label="비밀 열매 방식">
          {modes.map(({ mode, label }) => (
            <button key={mode} type="button" aria-pressed={fruit.mode === mode}
              disabled={isSaving || (fruit.is_mode_locked && fruit.mode !== mode)}
              onClick={() => { if (fruit.mode !== mode) void save(mode) }}>{label}</button>
          ))}
        </div>
        <p className="garden-fruit">
          {!fruit.is_partner_fruit_open
            ? isGift ? `내 나무가 다 자라면 ${nickname}님이 숨긴 선물을 받아요.` : `${nickname}님 나무가 다 자라면 ${nickname}님이 숨긴 벌칙을 내가 해요.`
            : fruit.partner_choice === null ? `열매가 열렸는데 ${nickname}님이 아직 ${kind}을 고르지 않았어요.`
            : <>열매가 열렸어요. {nickname}님이 숨긴 {kind}은 <strong>{secrets[fruit.partner_choice]}</strong></>}
        </p>
        <div className="garden-option">
          {nickname}님에게 숨길 {kind}
          <Select className="garden-secret" aria-label={`${nickname}님에게 숨길 ${kind}`} placeholder="고르기"
            options={secrets.map((label, index) => ({ value: String(index), label }))}
            value={fruit.my_choice === null ? '' : String(fruit.my_choice)}
            disabled={isSaving || (fruit.is_my_fruit_open && fruit.my_choice !== null)}
            onChange={(choice) => void save(fruit.mode, Number(choice))} />
        </div>
        <p className="garden-status" role="status">{message}</p>
        <small>{fruit.is_my_fruit_open
          ? fruit.my_choice === null ? `열매가 열렸어요. 고르면 ${nickname}님에게 바로 보여요.` : `열매가 열려서 ${nickname}님에게 보여요.`
          : `${isGift ? `${nickname}님 나무` : '내 나무'}가 다 자라면 ${nickname}님에게 보여요.`} 선물과 벌칙 중 무엇으로 할지는 둘이 같이 정해요.</small>
      </div>
    </section>
  )
}
