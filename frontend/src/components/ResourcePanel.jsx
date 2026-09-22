import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''
const WAS_LIST = ['was1-1', 'was1-2', 'was2-1', 'was2-2']

function Gauge({ label, value, max, unit, percent, colorVar }) {
  const pct = Math.min(Math.round(percent || 0), 100)
  const color = pct > 85 ? 'var(--danger)' : pct > 60 ? 'var(--warning)' : (colorVar || 'var(--accent)')
  return (
    <div className="resource-gauge-box">
      <div className="resource-gauge-header">
        <span className="resource-gauge-label">{label}</span>
        <span className="resource-gauge-value" style={{ color }}>{value}<span style={{ fontSize: 11, fontWeight: 400 }}>{unit}</span></span>
      </div>
      <div className="resource-gauge-track">
        <div className="resource-gauge-fill" style={{ width: `${pct}%`, background: color }} />
      </div>
      <div className="resource-gauge-pct">{pct}%</div>
    </div>
  )
}

export default function ResourcePanel() {
  const [was, setWas]       = useState('was1-1')
  const [data, setData]     = useState(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(async (w) => {
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/system-resources?was=${encodeURIComponent(w)}`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) { setData({ error: String(e) }) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => {
    load(was)
    const t = setInterval(() => load(was), 30000)
    return () => clearInterval(t)
  }, [was, load])

  const d = data || {}
  const mem = d.memory || {}
  const disk = d.disk || {}
  const loadAvg = d.load || {}
  const diskPctNum = parseFloat((disk.percent || '0%').replace('%', '')) || 0

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><div className="card-icon">🖥</div> 시스템 리소스</div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select className="form-select" value={was} onChange={e => setWas(e.target.value)}>
            {WAS_LIST.map(w => <option key={w} value={w}>{w}</option>)}
          </select>
          <button className="btn btn-ghost btn-sm" onClick={() => load(was)} disabled={loading}>
            {loading ? '…' : '↻'}
          </button>
        </div>
      </div>

      {d.error ? (
        <div style={{ padding: 16, color: 'var(--danger)', fontSize: 13 }}>⚠ {d.error}</div>
      ) : !data ? (
        <div className="empty-state">수집 중…</div>
      ) : (
        <div className="resource-grid">
          {/* Load Average */}
          <div className="resource-card">
            <div className="resource-card-title">⚡ Load Average</div>
            <div className="resource-load-row">
              {[['1분', loadAvg['1min']], ['5분', loadAvg['5min']], ['15분', loadAvg['15min']]].map(([label, val]) => (
                <div key={label} className="resource-load-item">
                  <div className="resource-load-val" style={{ color: (val||0) > 4 ? 'var(--danger)' : (val||0) > 2 ? 'var(--warning)' : 'var(--success)' }}>
                    {val ?? '-'}
                  </div>
                  <div className="resource-load-label">{label}</div>
                </div>
              ))}
            </div>
            <div style={{ fontSize: 11, color: 'var(--fg-subtle)', marginTop: 4 }}>host: {d.host}</div>
          </div>

          {/* Memory */}
          <div className="resource-card">
            <div className="resource-card-title">💾 메모리</div>
            <Gauge
              label={`${mem.used_mb || 0} MB / ${mem.total_mb || 0} MB`}
              value={mem.used_mb || 0} unit="MB"
              percent={mem.percent || 0}
            />
          </div>

          {/* Disk */}
          <div className="resource-card">
            <div className="resource-card-title">🗄 디스크 (/)</div>
            <Gauge
              label={`${Math.round((disk.used_kb||0)/1024/1024)}GB / ${Math.round((disk.total_kb||0)/1024/1024)}GB`}
              value={disk.percent || '0%'} unit=""
              percent={diskPctNum}
            />
          </div>
        </div>
      )}
      {d.checked && (
        <div style={{ padding: '4px 16px 8px', fontSize: 11, color: 'var(--fg-subtle)' }}>
          수집: {d.checked}
        </div>
      )}
    </div>
  )
}
