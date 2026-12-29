import { useEffect, useRef, useState } from 'react'

/** 서버 값을 읽고, 화면으로 돌아올 때마다 다시 읽음 (다른 기기에서 바꾼 것도 보이게).
 * value가 null이면 불러오는 중이거나(hasFailed false) 못 불러온 것(true). read는 컴포넌트 밖 함수여야 함 */
export function useServerValue<Value>(read: (signal: AbortSignal) => Promise<Value>) {
  const [value, setValue] = useState<Value | null>(null)
  const [hasFailed, setHasFailed] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)
  const loading = useRef<AbortController | null>(null)

  useEffect(() => {
    const load = () => {
      loading.current?.abort()
      const controller = new AbortController()
      loading.current = controller
      const { signal } = controller
      read(signal).then(
        (next) => {
          if (signal.aborted) return
          setValue(next)
          setHasFailed(false)
        },
        () => {
          if (!signal.aborted) setHasFailed(true) // 보던 값은 그대로 둠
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
  }, [read, reloadKey])

  return {
    value,
    hasFailed,
    reload: () => setReloadKey((key) => key + 1),
    /** 방금 저장하고 받은 값을 보여 줌. 저장 전에 보낸 읽기가 늦게 와서 되돌리지 않게 멈춤 */
    show: (next: Value) => {
      loading.current?.abort()
      setValue(next)
      setHasFailed(false)
    },
  }
}
