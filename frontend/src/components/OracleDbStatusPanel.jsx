import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

export default function OracleDbStatusPanel() {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/oracle-db-status`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) { setData({ error: String(e) }) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])

  if (!data && loading) return <div className="empty-state"><div className="spinner" style={{ margin: '0 auto 8px' }} />조회 중…</div>
  if (!data) return <div className="empty-state">데이터 없음</div>
  if (data.error) return (
    <div style={{ padding: '12px 16px', display: 'flex', gap: 12, alignItems: 'center' }}>
      <span style={{ color: 'var(--danger)', fontSize: 13 }}>⚠ {data.error}</span>
      <button className="btn btn-ghost btn-sm" onClick={load}>↻ 재시도</button>
    </div>
  )

  const inst    = data.instance || {}
  const sga     = data.sga || []
  const pga     = data.pga || []
  const params  = data.params || []
  const sessions = data.sessions || []

  const sgaTotal = data.sga_total_mb || 0
  const sessionMap = Object.fromEntries(sessions.map(s => [s.status, s.cnt]))

  return (
    <div className="odb-wrap" style={{ padding: '12px 16px', display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* 인스턴스 정보 */}
      <div className="odb-section">
        <div className="odb-section-title">인스턴스 정보</div>
        <div className="odb-info-grid">
          <div className="odb-info-item"><span className="odb-info-label">Instance</span><span className="odb-info-val">{inst.instance_name || '-'}</span></div>
          <div className="odb-info-item"><span className="odb-info-label">Host</span><span className="odb-info-val">{inst.host_name || '-'}</span></div>
          <div className="odb-info-item"><span className="odb-info-label">Version</span><span className="odb-info-val">{inst.version || '-'}</span></div>
          <div className="odb-info-item"><span className="odb-info-label">Status</span>
            <span className={`status-badge ${inst.status === 'OPEN' ? 'up' : 'down'}`} style={{ fontSize: 10 }}>{inst.status || '-'}</span>
          </div>
          <div className="odb-info-item"><span className="odb-info-label">시작 시각</span><span className="odb-info-val">{inst.startup_time || '-'}</span></div>
          <div className="odb-info-item"><span className="odb-info-label">가동 시간</span><span className="odb-info-val">{inst.uptime_hours != null ? `${inst.uptime_hours}시간` : '-'}</span></div>
          <div className="odb-info-item"><span className="odb-info-label">모드</span><span className="odb-info-val">{data.mode || '-'}</span></div>
          <div className="odb-info-item">
            <span className="odb-info-label">세션</span>
            <span className="odb-info-val">
              {Object.entries(sessionMap).map(([s, c]) => (
                <span key={s} style={{ marginRight: 8 }}>
                  <span style={{ color: s === 'ACTIVE' ? 'var(--success)' : 'var(--fg-muted)', fontSize: 11 }}>{s}</span>
                  <strong style={{ marginLeft: 3 }}>{c}</strong>
                </span>
              ))}
            </span>
          </div>
        </div>
      </div>

      {/* SGA / PGA */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <div className="odb-section">
          <div className="odb-section-title">SGA <span className="odb-total-badge">{sgaTotal} MB</span></div>
          <div className="odb-mem-list">
            {sga.map((s) => {
              const pct = sgaTotal > 0 ? Math.min(100, Math.round(s.value_mb * 100 / sgaTotal)) : 0
              return (
                <div key={s.name} className="odb-mem-item">
                  <div className="odb-mem-header">
                    <span className="odb-mem-name">{s.name}</span>
                    <span className="odb-mem-val">{s.value_mb} MB</span>
                  </div>
                  <div className="resource-gauge-track" style={{ height: 4, marginTop: 2 }}>
                    <div className="resource-gauge-fill" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        <div className="odb-section">
          <div className="odb-section-title">PGA</div>
          <div className="odb-mem-list">
            {pga.map((s) => (
              <div key={s.name} className="odb-mem-item">
                <div className="odb-mem-header">
                  <span className="odb-mem-name" style={{ fontSize: 11 }}>{s.name}</span>
                  <span className="odb-mem-val">{s.value_mb} MB</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 주요 파라미터 */}
      <div className="odb-section">
        <div className="odb-section-title">주요 파라미터</div>
        <div className="odb-params-grid">
          {params.map((p) => (
            <div key={p.name} className="odb-param-item">
              <span className="odb-param-name">{p.name}</span>
              <span className="odb-param-val">{p.value}</span>
            </div>
          ))}
        </div>
      </div>

      <div style={{ fontSize: 11, color: 'var(--fg-subtle)', textAlign: 'right', marginTop: -8 }}>
        수집: {data.checked}
        <button className="btn btn-ghost btn-sm" style={{ marginLeft: 8 }} onClick={load} disabled={loading}>
          {loading ? '…' : '↻ 새로고침'}
        </button>
      </div>
    </div>
  )
}
