// 가격과 단계는 서버가 정함 (api.md 8-14, app/services/gardens.py). 여기는 보여 주기용이라 같이 고침
export const gardenPets = [
  { name: '다람쥐', cost: 25 },
  { name: '고양이', cost: 40 },
  { name: '강아지', cost: 40 },
  { name: '새', cost: 15 },
  { name: '나비', cost: 15 },
  { name: '애벌레', cost: 5 },
  // 저장된 구매 번호가 순서라서 새 펫은 맨 뒤에만 더함
  { name: '회색 태비', cost: 60 },
  { name: '샴 고양이', cost: 60 },
  { name: '비숑', cost: 60 },
  { name: '웰시코기', cost: 60 },
] as const

export const gardenStages = [
  { name: '새싹', water: 0 },
  { name: '묘목', water: 4 },
  { name: '작은 나무', water: 8 },
  { name: '큰 나무', water: 14 },
  { name: '열매', water: 20 },   // 가입할 때 받는 물방울 10개로는 다 자라지 않게, 나머지는 챌린지로 모음
] as const

// 나무에 숨기는 비밀 열매 (api.md 8-15). 서버에 번호로 저장해서 새 항목은 맨 뒤에만 더함. 벌칙은 가볍게 웃고 넘길 것만
export const gardenSecrets = {
  GIFT: ['영화 쏘기', '안마 10분', '소원 하나'],
  PENALTY: ['커피 사기', '설거지 하루', '웃긴 셀카 보내기'],
} as const
