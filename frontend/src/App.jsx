import { useState, useEffect, useCallback } from 'react'
import Dashboard from './components/Dashboard.jsx'
import LogViewer from './components/LogViewer.jsx'
import SqlModal from './components/SqlModal.jsx'
import WasModal from './components/WasModal.jsx'
import HistoryPanel from './components/HistoryPanel.jsx'
import SessionPanel from './components/SessionPanel.jsx'
import ActionHistoryPanel from './components/ActionHistoryPanel.jsx'
import DataLineagePanel from './components/DataLineagePanel.jsx'
import ContractPanel from './components/ContractPanel.jsx'
import WasTerminalPanel from './components/WasTerminalPanel.jsx'

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme)
  localStorage.setItem('theme', theme)
}

export default function App() {
  const [theme, setTheme]           = useState(() => localStorage.getItem('theme') || 'light')
  const [activeTab, setActiveTab]   = useState('dash')
  const [sqlModalId, setSqlModalId] = useState(null)
  const [wasModal, setWasModal]     = useState(null)
  const [notifPerm, setNotifPerm]   = useState('default')

  useEffect(() => { applyTheme(theme) }, [theme])

  // 브라우저 알림 권한 초기화
  useEffect(() => {
    if (!('Notification' in window)) return
    setNotifPerm(Notification.permission)
    if (Notification.permission === 'default') {
      Notification.requestPermission().then(p => setNotifPerm(p))
    }
  }, [])

  const sendNotif = useCallback((title, body) => {
    if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
      new Notification(title, { body })
    }
  }, [])

  const requestNotif = () => {
    if (!('Notification' in window)) return alert('이 브라우저는 알림을 지원하지 않습니다.')
    Notification.requestPermission().then(p => setNotifPerm(p))
  }

  const toggleTheme = () => setTheme(t => t === 'light' ? 'dark' : 'light')

  const downloadScreenshot = async () => {
    try {
      const canvas = await window.html2canvas(document.body, { useCORS: true, backgroundColor: null })
      const a = document.createElement('a')
      const ts = new Date().toISOString().replace(/[:.]/g, '-')
      a.href = canvas.toDataURL('image/png')
      a.download = `monitoring-${ts}.png`
      document.body.appendChild(a); a.click(); document.body.removeChild(a)
    } catch (e) { alert('스크린샷 실패: ' + e) }
  }

  const openSql = useCallback((id) => setSqlModalId(id), [])
  const closeSql = useCallback(() => setSqlModalId(null), [])
  const openWas = useCallback((name, action = null) => setWasModal({ name, action }), [])
  const closeWas = useCallback(() => setWasModal(null), [])

  const TABS = [
    { id: 'dash',      icon: '📊', label: '대시보드' },
    { id: 'session',   icon: '🔗', label: 'Oracle 세션' },
    { id: 'history',   icon: '📅', label: '이력' },
    { id: 'actionlog', icon: '🗂️', label: '작업이력' },
    { id: 'logs',      icon: '📋', label: '로그 뷰어' },
    { id: 'lineage',   icon: '🗺️', label: '인터페이스 맵' },
    { id: 'contracts', icon: '📑', label: '계약업체 관리' },
    { id: 'wasterm',   icon: '🖥️', label: 'WAS 터미널' },
  ]

  return (
    <div className="app-layout">

      {/* Sticky Header */}
      <header className="app-header">
        <div className="header-brand">
          <div className="brand-icon">⬡</div>
          <div>
            <div className="brand-name">운영 모니터링</div>
            <div className="brand-sub">WAS · DB · Apache</div>
          </div>
        </div>

        <div className="header-spacer" />

        <nav className="header-nav">
          {TABS.map(t => (
            <button
              key={t.id}
              className={`nav-tab${activeTab === t.id ? ' active' : ''}`}
              onClick={() => setActiveTab(t.id)}
            >
              <span>{t.icon}</span> {t.label}
            </button>
          ))}
        </nav>

        <div className="header-spacer" />

        <div className="header-actions">
          <div className="live-dot" title="실시간 수집 중" />
          <button
            className="icon-btn"
            onClick={notifPerm === 'granted' ? undefined : requestNotif}
            title={notifPerm === 'granted' ? '알림 활성화됨' : notifPerm === 'denied' ? '알림 차단됨 (브라우저 설정 확인)' : '알림 허용 클릭'}
            style={{ opacity: notifPerm === 'denied' ? 0.4 : 1 }}
          >
            {notifPerm === 'granted' ? '🔔' : '🔕'} 알림
          </button>
          <button className="icon-btn" onClick={downloadScreenshot} title="PNG 저장">
            📷 스크린샷
          </button>
          <button className="icon-btn" onClick={toggleTheme} title="테마 전환">
            {theme === 'dark' ? '☀️ 라이트' : '🌙 다크'}
          </button>
        </div>
      </header>

      <main className="app-main">
        {activeTab === 'dash' && (
          <Dashboard onOpenSql={openSql} onOpenWas={openWas} onNotify={sendNotif} />
        )}
        {activeTab === 'session'   && <SessionPanel />}
        {activeTab === 'history'   && <HistoryPanel />}
        {activeTab === 'actionlog' && <ActionHistoryPanel />}
        {activeTab === 'logs'      && <LogViewer />}
        {activeTab === 'lineage'   && <DataLineagePanel />}
        {activeTab === 'contracts' && <ContractPanel />}
        {activeTab === 'wasterm'   && <WasTerminalPanel />}
      </main>

      {sqlModalId && (
        <SqlModal sqlId={sqlModalId} onClose={closeSql} />
      )}
      {wasModal && (
        <WasModal wasName={wasModal.name} initialAction={wasModal.action} onClose={closeWas} />
      )}
    </div>
  )
}
