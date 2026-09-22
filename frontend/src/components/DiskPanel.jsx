import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

function MountBar({ m }) {
  const pct = m.pct ?? 0
  const cls = pct >= 90 ? 'danger' : pct >= 80 ? 'warn' : ''
  const totalGb = (m.total_kb / 1024 / 1024).toFixed(1)
  const usedGb  = (m.used_kb  / 1024 / 1024).toFixed(1)
  return (
    <div className="disk-mount-item">
      <div className="disk-mount-header">
        <span className="disk-mount-path">{m.mount}</span>
        <span className="disk-mount-fs">{m.fs}</span>
        <span className="disk-mount-usage">{usedGb} / {totalGb} GB</span>
        <span className={`disk-mount-pct ${cls}`}>{pct}%</span>
      </div>
      <div className="resource-gauge-track">
        <div className={`resource-gauge-fill ${cls}`} style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
    </div>
  )
}

function ServerDisk({ srv }) {
  const allPct = (srv.mounts || []).map(m => m.pct ?? 0)
  const maxPct = allPct.length > 0 ? Math.max(...allPct) : 0
  const hasAlert = maxPct >= 90

  return (
    <div className={`disk-server-card${hasAlert ? ' disk-server-alert' : ''}`}>
      <div className="disk-server-header">
        <span className="disk-server-icon">🖥️</span>
        <span className="disk-server-label">{srv.label}</span>
        <span className="disk-server-host">{srv.host}</span>
        {srv.status === 'error' && (
          <span style={{ marginLeft: 'auto', color: 'var(--danger)', fontSize: 11 }}>⚠ {srv.error?.slice(0, 40)}</span>
        )}
        {hasAlert && <span className="disk-alert-badge">⚠ {maxPct}%</span>}
      </div>
      {(srv.mounts || []).length === 0 ? (
        <div style={{ padding: '8px 12px', fontSize: 12, color: 'var(--fg-subtle)' }}>
          {srv.status === 'error' ? '수집 실패' : '마운트 정보 없음'}
        </div>
      ) : (
        <div className="disk-mount-list">
          {(srv.mounts || []).map(m => <MountBar key={m.mount} m={m} />)}
        </div>
      )}
    </div>
  )
}

export default function DiskPanel() {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/disk-status`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) { setData({ servers: [], error: String(e) }) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])

  const servers = data?.servers || []

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><div className="card-icon">💿</div> 파일시스템 디스크</div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {data?.checked && <span style={{ fontSize: 11, color: 'var(--fg-subtle)' }}>{data.checked.slice(11, 19)}</span>}
          <button className="btn btn-ghost btn-sm" onClick={load} disabled={loading}>
            {loading ? '…' : '↻ 새로고침'}
          </button>
        </div>
      </div>

      {data?.error && <div style={{ padding: '8px 16px', color: 'var(--danger)', fontSize: 12 }}>⚠ {data.error}</div>}

      {!data && loading ? (
        <div className="empty-state"><div className="spinner" style={{ margin: '0 auto 8px' }} />수집 중…</div>
      ) : servers.length === 0 ? (
        <div className="empty-state">서버 설정 없음</div>
      ) : (
        <div className="disk-grid">
          {servers.map(srv => <ServerDisk key={srv.key} srv={srv} />)}
        </div>
      )}
    </div>
  )
}
