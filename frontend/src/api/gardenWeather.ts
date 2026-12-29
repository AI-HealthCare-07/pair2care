import { apiFetch, toApiError } from './client'

export const gardenRegions = [
  '서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기',
  '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주',
] as const

export type GardenRegion = typeof gardenRegions[number]

export const gardenWeatherLabels = {
  clear: '맑음',
  cloudy: '흐림',
  rain: '비',
  snow: '눈',
} as const

export type GardenWeatherScene = keyof typeof gardenWeatherLabels

const mockScenes: Partial<Record<GardenRegion, GardenWeatherScene>> = {
  서울: 'clear', 부산: 'rain', 강원: 'snow', 제주: 'cloudy',
}

export async function fetchGardenWeather(region: GardenRegion, signal: AbortSignal): Promise<GardenWeatherScene | null> {
  if (import.meta.env.VITE_USE_MOCK === 'true') return mockScenes[region] ?? null
  const response = await apiFetch(`/garden/weather?${new URLSearchParams({ region })}`, { signal })
  if (!response.ok) throw await toApiError(response)
  const { scene } = (await response.json()) as { scene: unknown }
  return typeof scene === 'string' && Object.hasOwn(gardenWeatherLabels, scene) ? scene as GardenWeatherScene : null
}
