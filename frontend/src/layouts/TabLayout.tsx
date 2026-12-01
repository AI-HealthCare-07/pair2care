import { Outlet } from 'react-router-dom'
import BottomNav from '../components/common/BottomNav'

export default function TabLayout() {
  return (
    <div>
      <main className="tab-layout-content">
        <Outlet />   {/* 지금 주소에 맞는 자식 페이지가 여기에 그려짐 */}
      </main>
      <BottomNav />
    </div>
  )
}