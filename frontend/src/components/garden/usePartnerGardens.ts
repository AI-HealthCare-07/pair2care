import { useEffect, useRef, useState } from 'react'
import { listPartnerGardens, type GardenFruit, type PartnerGarden } from '../../api/gardens'
import { isPairEnabled } from '../../api/pairs'

/** 짝꿍 정원. gardens가 null이면 불러오는 중이거나(hasFailed false) 못 불러온 것(true) */
export function usePartnerGardens() {
  const [gardens, setGardens] = useState<PartnerGarden[] | null>(null)
  const [hasFailed, setHasFailed] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)
  const loading = useRef<AbortController | null>(null)

  useEffect(() => {
    if (!isPairEnabled) return
    const load = () => {
      loading.current?.abort()
      const controller = new AbortController()
      loading.current = controller
      const { signal } = controller
      listPartnerGardens(signal).then(
        (items) => {
          if (signal.aborted) return
          setGardens(items)
          setHasFailed(false)
        },
        () => {
          if (!signal.aborted) setHasFailed(true) // 보던 정원은 그대로 둠
        },
      )
    }
    const onVisible = () => {
      if (document.visibilityState === 'visible') load()
    }
    load()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      loading.current?.abort()
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [reloadKey])

  const reload = () => setReloadKey((key) => key + 1)
  /** 저장한 열매를 바로 보여 주고, 짝꿍이 바꾼 것도 맞추려고 다시 불러옴 */
  function showFruit(partnerId: number, fruit: GardenFruit) {
    loading.current?.abort() // 저장 전에 보낸 요청이 늦게 와서 옛 열매로 되돌리지 않게
    setGardens((items) => items && items.map((item) => (item.user_id === partnerId ? { ...item, fruit } : item)))
    reload()
  }
  return { gardens, hasFailed, reload, showFruit }
}
