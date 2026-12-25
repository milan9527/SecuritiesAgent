import { Routes, Route, Navigate } from 'react-router-dom'
import { Toaster } from 'react-hot-toast'
import { useAuthStore } from './store/authStore'
import Layout from './components/Layout'
import LoginPage from './pages/LoginPage'
import DownloadPage from './pages/DownloadPage'
import DashboardPage from './pages/DashboardPage'
import MarketPage from './pages/MarketPage'
import PortfolioPage from './pages/PortfolioPage'
import QuantPage from './pages/QuantPage'
import ChatPage from './pages/ChatPage'
import SkillsPage from './pages/SkillsPage'
import AnalysisPage from './pages/AnalysisPage'
import SettingsPage from './pages/SettingsPage'
import DocumentsPage from './pages/DocumentsPage'
import SchedulerPage from './pages/SchedulerPage'
import WorkspacePage from './pages/WorkspacePage'

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  if (!isAuthenticated) return <Navigate to="/login" replace />
  return <>{children}</>
}

export default function App() {
  return (
    <>
      <Toaster
        position="top-right"
        toastOptions={{
          style: { background: '#1a2332', color: '#e5e7eb', border: '1px solid #2d3f52' },
        }}
      />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/download" element={<DownloadPage />} />
        <Route
          path="/*"
          element={
            <ProtectedRoute>
              <Layout>
                <Routes>
                  <Route path="/" element={<DashboardPage />} />
                  <Route path="/analysis" element={<AnalysisPage />} />
                  <Route path="/market" element={<MarketPage />} />
                  <Route path="/watchlist" element={<Navigate to="/market" replace />} />
                  <Route path="/portfolio" element={<PortfolioPage />} />
                  <Route path="/strategy" element={<Navigate to="/quant" replace />} />
                  <Route path="/quant" element={<QuantPage />} />
                  <Route path="/chat" element={<ChatPage />} />
                  <Route path="/skills" element={<SkillsPage />} />
                  <Route path="/documents" element={<DocumentsPage />} />
                  <Route path="/workspace" element={<WorkspacePage />} />
                  <Route path="/scheduler" element={<SchedulerPage />} />
                  <Route path="/settings" element={<SettingsPage />} />
                </Routes>
              </Layout>
            </ProtectedRoute>
          }
        />
      </Routes>
    </>
  )
}
