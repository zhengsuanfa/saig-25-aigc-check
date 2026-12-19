import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes, Link } from 'react-router-dom'
import './styles.css'
import { ToastProvider } from './hooks'
import { Shell } from './components/Shell'
import BatchPage from './pages/BatchPage'
import LocatePage from './pages/LocatePage'
import LabelPage from './pages/LabelPage'
import ReadbackPage from './pages/ReadbackPage'
import ArchivePage from './pages/ArchivePage'
import HelpPage from './pages/HelpPage'
import JudgePage from './pages/JudgePage'
import JudgeReport from './pages/JudgeReport'

function NotFound() {
  return <div className="empty"><h3>页面不存在</h3><Link to="/">返回批量检查</Link></div>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ToastProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/judge" element={<JudgePage />} />
          <Route path="/judge/report" element={<JudgeReport />} />
          <Route path="/" element={<Shell><BatchPage /></Shell>} />
          <Route path="/works/:id/locate" element={<Shell><LocatePage /></Shell>} />
          <Route path="/works/:id/label" element={<Shell><LabelPage /></Shell>} />
          <Route path="/works/:id/readback" element={<Shell><ReadbackPage /></Shell>} />
          <Route path="/archive" element={<Shell><ArchivePage /></Shell>} />
          <Route path="/help" element={<Shell><HelpPage /></Shell>} />
          <Route path="*" element={<Shell><NotFound /></Shell>} />
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  </StrictMode>,
)
