// frontend/src/components/meal/mealPhotoSrc.ts
// 식단 사진 주소를 언제 바꿀지 (순수 함수, #265 사진 저장소)
//  - 10-3·10-4의 image_url은 조회할 때마다 새로 만든 서명 URL(10분 유효)이라, 같은 사진이어도 주소가 매번 달라짐
//  - S-22는 분석을 기다리는 동안 10초마다 10-4를 다시 부르므로, 주소가 바뀔 때마다 사진을 바꾸면 10초마다 다시 받고 깜빡임
//  → 보여 주던 사진이 잘 보이면 그 주소를 계속 쓰고, 비어 있거나 못 불러왔을 때(10분이 지나 막힘)만 새 주소로 바꿈

export interface PhotoState {
  shown: string // 지금 <img>에 넣은 주소 ('' = 아직 없음)
  broken: boolean // 지금 주소를 못 불러왔는지
}

/** 새 조회 결과의 주소(incoming)를 받았을 때 다음 상태. 바꿀 필요가 없으면 같은 객체를 그대로 돌려줌 */
export function nextPhotoState(state: PhotoState, incoming: string): PhotoState {
  if (incoming === state.shown) return state
  if (!incoming) return state // 새 주소가 비면 보던 사진을 유지
  if (!state.shown || state.broken) return { shown: incoming, broken: false }
  return state // 잘 보이는 중이면 주소만 달라도 그대로
}
