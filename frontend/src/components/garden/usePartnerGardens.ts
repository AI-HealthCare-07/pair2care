import { useEffect, useState } from 'react'
import { listPartnerGardens, type PartnerGarden } from '../../api/gardens'
import { isPairEnabled } from '../../api/pairs'

/** 짝꿍 정원. 불러오는 중이거나 못 불러오면 gardens가 null → 내 나무만 보임 */
export function usePartnerGardens() {
  const [gardens, setGardens] = useState<PartnerGarden[] | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    if (!isPairEnabled) return
    let controller = new AbortController()
    const load = () => {
      controller.abort()
      controller = new AbortController()
      const { signal } = controller
      listPartnerGardens(signal).then(
        (items) => {
          if (!signal.aborted) setGardens(items)
        },
        () => {}, // 못 불러오면 보던 정원을 그대로 둠
      )
    }
    const onVisible = () => {
      if (document.visibilityState === 'visible') load()
    }
    load()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      controller.abort()
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [reloadKey])

  return { gardens, reload: () => setReloadKey((key) => key + 1) }
}
