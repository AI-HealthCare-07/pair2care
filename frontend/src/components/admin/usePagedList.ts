// 커서로 이어 받는 목록 (회원, 관리자). load가 바뀌면 첫 쪽부터 다시 받고, 늦게 온 이전 응답은 버림
import { useEffect, useRef, useState } from 'react'
import { useAdminError } from './useAdminError'

interface Page {
  items: unknown[]
  next_cursor: number | null
}

interface State<P extends Page> {
  load: (cursor: number | null) => Promise<P>
  items: P['items'][number][]
  page: P | null // 마지막으로 받은 쪽
  error: string | null
  isLoadingMore: boolean
}

/** load는 useCallback으로 감싸서 넘길 것 */
export function usePagedList<P extends Page>(load: (cursor: number | null) => Promise<P>, failText: string) {
  const [state, setState] = useState<State<P> | null>(null)
  const toMessage = useAdminError()
  const latest = useRef<typeof load | null>(null) // 화면을 떠났으면 null

  useEffect(() => {
    latest.current = load
    load(null).then(
      (page) => {
        if (latest.current === load) setState({ load, items: page.items, page, error: null, isLoadingMore: false })
      },
      (err: unknown) => {
        if (latest.current !== load) return
        const error = toMessage(err, failText)
        if (error) setState({ load, items: [], page: null, error, isLoadingMore: false })
      },
    )
    return () => {
      latest.current = null
    }
  }, [load, failText, toMessage])

  const current = state?.load === load ? state : null // 조건을 바꾼 직후에는 이전 목록을 보여 주지 않음

  async function loadMore() {
    const cursor = current?.page?.next_cursor
    if (!current || !cursor || current.isLoadingMore) return
    setState({ ...current, error: null, isLoadingMore: true })
    try {
      const page = await load(cursor)
      if (latest.current === load)
        setState({ load, items: [...current.items, ...page.items], page, error: null, isLoadingMore: false })
    } catch (err) {
      if (latest.current !== load) return
      const error = toMessage(err, failText)
      if (error) setState({ ...current, error, isLoadingMore: false })
    }
  }

  return {
    items: current?.items ?? [],
    page: current?.page ?? null,
    error: current?.error ?? null,
    isLoading: current === null || current.isLoadingMore,
    hasMore: Boolean(current?.page?.next_cursor),
    loadMore,
  }
}
