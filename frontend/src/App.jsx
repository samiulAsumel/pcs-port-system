import { Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Port from './pages/Port.jsx'
import Infrastructure from './pages/Infrastructure.jsx'
import Architecture from './pages/Architecture.jsx'
import BackupRecovery from './pages/BackupRecovery.jsx'

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="port" element={<Port />} />
        <Route path="infrastructure" element={<Infrastructure />} />
        <Route path="architecture" element={<Architecture />} />
        <Route path="backup" element={<BackupRecovery />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
