import { useOutletContext } from 'react-router-dom'
import type { DashboardSummary } from '../api/dashboard'
import type { Disease } from '../api/predictions'

/** RecordsLayout이 탭 내용(RecordsPage)에 넘기는 값 */
/** topTrend : 맨 위에 추이를 둔 질환. 탭 안에서는 같은 추이를 또 그리지 않음. undefined면 아직 모름 */
export type RecordsOutlet = { summary: DashboardSummary | null; today: string; topTrend: Disease | null | undefined }

export const useRecordsOutlet = () => useOutletContext<RecordsOutlet>()
