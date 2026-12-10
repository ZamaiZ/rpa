import { Route, Routes } from 'react-router-dom'
import { Shell } from '@/components/app/shell'
import Dashboard from '@/pages/dashboard'
import NewRun from '@/pages/new-run'
import Live from '@/pages/live'
import History from '@/pages/history'
import SessionDetail from '@/pages/session-detail'
import SettingsPage from '@/pages/settings'
import Diagnostics from '@/pages/diagnostics'

export default function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="nova" element={<NewRun />} />
        <Route path="ao-vivo" element={<Live />} />
        <Route path="historico" element={<History />} />
        <Route path="historico/:cmd/:id" element={<SessionDetail />} />
        <Route path="configuracoes" element={<SettingsPage />} />
        <Route path="diagnostico" element={<Diagnostics />} />
        <Route path="*" element={<Dashboard />} />
      </Route>
    </Routes>
  )
}
