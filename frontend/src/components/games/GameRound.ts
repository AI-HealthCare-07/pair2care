export type GameRound = {
  level: number
  round: number
  revealed: boolean
  onFinish: (success: boolean) => void
}

export const maxGameLevel = 5
