import { useOutletContext } from 'react-router-dom'
import type { DashboardSummary } from '../api/dashboard'

/** RecordsLayout이 탭 내용(RecordsPage)에 넘기는 값 */
export type RecordsOutlet = { summary: DashboardSummary | null; today: string }

export const useRecordsOutlet = () => useOutletContext<RecordsOutlet>()
