import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

const STATUS_LABELS = {
  Threads_connected:   { label: '연결 수',      icon: '🔗' },
  Threads_running:     { label: '실행 중',       icon: '⚡' },
  Questions:           { label: '총 쿼리',       icon: '📊' },
  Slow_queries:        { label: '슬로우 쿼리',   icon: '🐢' },
  Com_select:          { label: 'SELECT',        icon: '' },
  Com_insert:          { label: 'INSERT',        icon: '' },
  Com_update:          { label: 'UPDATE',        icon: '' },
  Com_delete:          { label: 'DELETE',        icon: '' },
  Open_tables:         { label: '오픈 테이블',   icon: '' },
  Opened_tables:       { label: '누적 오픈',     icon: '' },
  Table_locks_waited:  { label: 'Lock 대기',     icon: '🔒' },
  Innodb_row_lock_waits: { label: 'Row Lock 대기', icon: '🔒' },
}

const SUMMARY_KEYS = ['Threads_connected', 'Threads_running', 'Slow_queries', 'Table_locks_waited']

export default function MariaDbPanel() {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(false)
  const [tab, setTab]         = useState('status')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/mariadb-status`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) { setData({ error: String(e) }) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => {
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [load])

  const st = data?.status || {}
  const processes = data?.processes || []

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><div className="card-icon">🐬</div> MariaDB 모니터링</div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {data && !data.error && (
            <span style={{ fontSize: 11, color: 'var(--fg-muted)' }}>{data.host} · 가동 {data.uptime_str}</span>
          )}
          <button className="btn btn-ghost btn-sm" onClick={load} disabled={loading}>
            {loading ? '…' : '↻ 새로고침'}
          </button>
        </div>
      </div>

      {data?.error ? (
        <div style={{ padding: '12px 16px', color: 'var(--danger)', fontSize: 13 }}>⚠ {data.error}</div>
      ) : !data ? (
        <div className="empty-state"><div className="spinner" style={{ margin: '0 auto 8px' }} />수집 중…</div>
      ) : (
        <>
          {/* 요약 수치 */}
          <div className="mdb-summary-row">
            {SUMMARY_KEYS.map(k => {
              const v = st[k] ?? '-'
              const meta = STATUS_LABELS[k] || { label: k, icon: '' }
              const isWarn = (k === 'Slow_queries' && parseInt(v) > 0) ||
                             (k === 'Table_locks_waited' && parseInt(v) > 0)
              return (
                <div key={k} className="mdb-stat">
                  <span className="mdb-stat-val" style={{ color: isWarn ? 'var(--warning)' : undefined }}>
                    {parseInt(v).toLocaleString?.() ?? v}
                  </span>
                  <span className="mdb-stat-label">{meta.icon} {meta.label}</span>
                </div>
              )
            })}
            <div className="mdb-stat">
              <span className="mdb-stat-val" style={{ color: data.bp_hit_pct >= 99 ? 'var(--success)' : 'var(--warning)' }}>
                {data.bp_hit_pct}%
              </span>
              <span className="mdb-stat-label">BP Hit Rate</span>
            </div>
          </div>

          {/* 탭 */}
          <div className="history-tabs">
            <button className={`history-tab${tab === 'status' ? ' active' : ''}`} onClick={() => setTab('status')}>
              상태 변수
            </button>
            <button className={`history-tab${tab === 'proc' ? ' active' : ''}`} onClick={() => setTab('proc')}>
              프로세스 <span className="history-badge">{processes.length}</span>
            </button>
          </div>

          {tab === 'status' && (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead><tr><th>변수</th><th>설명</th><th style={{ textAlign: 'right' }}>값</th></tr></thead>
                <tbody>
                  {Object.entries(st).map(([k, v]) => {
                    const meta = STATUS_LABELS[k]
                    return (
                      <tr key={k}>
                        <td style={{ fontFamily: 'ui-monospace,monospace', fontSize: 11 }}>{k}</td>
                        <td style={{ fontSize: 11, color: 'var(--fg-muted)' }}>{meta?.label || ''}</td>
                        <td className="td-num">{parseInt(v).toLocaleString?.() ?? v}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}

          {tab === 'proc' && (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr><th>ID</th><th>User</th><th>Host</th><th>DB</th><th>Command</th><th style={{ textAlign: 'right' }}>Time(s)</th><th>State</th><th>SQL</th></tr>
                </thead>
                <tbody>
                  {processes.length === 0 && (
                    <tr><td colSpan={8}><div className="empty-state">프로세스 없음</div></td></tr>
                  )}
                  {processes.map((p) => (
                    <tr key={p.id}>
                      <td className="td-num" style={{ fontSize: 11 }}>{p.id}</td>
                      <td><strong>{p.user}</strong></td>
                      <td style={{ fontSize: 11, color: 'var(--fg-subtle)' }}>{p.host}</td>
                      <td style={{ fontSize: 11 }}>{p.db || '-'}</td>
                      <td style={{ fontSize: 11 }}>
                        <span className={`status-badge ${p.command === 'Query' ? 'up' : ''}`} style={{ fontSize: 10 }}>
                          {p.command}
                        </span>
                      </td>
                      <td className="td-num" style={{ color: parseInt(p.time) > 5 ? 'var(--danger)' : parseInt(p.time) > 1 ? 'var(--warning)' : undefined }}>
                        {p.time}
                      </td>
                      <td style={{ fontSize: 11, color: 'var(--fg-muted)' }}>{p.state || '-'}</td>
                      <td style={{ fontSize: 11, color: 'var(--fg-subtle)', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                          title={p.info}>{p.info || '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div style={{ padding: '4px 16px 8px', fontSize: 11, color: 'var(--fg-subtle)' }}>
            수집: {data.checked?.slice(0, 19).replace('T', ' ')}
          </div>
        </>
      )}
    </div>
  )
}
