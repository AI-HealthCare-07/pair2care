export type GameRound = {
  level: number
  round: number
  revealed: boolean
  onFinish: (success: boolean) => void   // 성공이나 실패로 끝날 때 한 번
}

export const maxGameLevel = 5
export const maxPictureMisses = 5
export const maxSudokuMistakes = 3
export const maxTriesPerPair = 3
