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
import { STATIC_DEMO, STATIC_DEMO_NOTICE } from './api'

if (STATIC_DEMO) {
  // Static demo: no file ever leaves the browser. File pickers do not open and dropped files are ignored.
  const refuse = (ev: Event) => {
    ev.preventDefault()
    ev.stopPropagation()
    window.alert('演示版不可用：线上静态演示版不接收上传。请按 README 本地运行后再导入图片或证据。')
  }
  document.addEventListener('click', (ev) => { if (ev.target instanceof HTMLInputElement && ev.target.type === 'file') refuse(ev) }, true)
  document.addEventListener('dragover', (ev) => ev.preventDefault(), true)
  document.addEventListener('drop', refuse, true)
}

function StaticDemoBanner() {
  if (!STATIC_DEMO) return null
  return <div className="static-demo-banner" role="note" data-testid="static-demo-banner">{STATIC_DEMO_NOTICE} · 检测与登记不是法律意见</div>
}

function NotFound() {
  return <div className="empty"><h3>页面不存在</h3><Link to="/">返回批量检查</Link></div>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ToastProvider>
      <StaticDemoBanner />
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
