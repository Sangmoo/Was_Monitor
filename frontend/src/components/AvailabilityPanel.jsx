import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

function UptimeBar({ pct }) {
  const cls = pct >= 99 ? '' : pct >= 95 ? 'warn' : 'danger'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{ flex: 1, height: 8, background: 'var(--surface-raised)', borderRadius: 4, overflow: 'hidden', border: '1px solid var(--border)' }}>
        <div style={{ height: '100%', width: `${Math.min(pct, 100)}%`, borderRadius: 4,
          background: cls === 'danger' ? 'var(--danger)' : cls === 'warn' ? 'var(--warning)' : 'var(--success)',
          transition: 'width .3s' }} />
      </div>
      <span style={{ fontSize: 12, fontWeight: 700, minWidth: 52, textAlign: 'right',
        color: cls === 'danger' ? 'var(--danger)' : cls === 'warn' ? 'var(--warning)' : 'var(--success)' }}>
        {pct}%
      </span>
    </div>
  )
}

function IncidentList({ incidents }) {
  const [open, setOpen] = useState(false)
  if (!incidents || incidents.length === 0) return <span style={{ color: 'var(--success)', fontSize: 11 }}>없음</span>
  return (
    <span>
      <button className="td-link" onClick={() => setOpen(v => !v)} style={{ fontSize: 11 }}>
        {incidents.length}건 {open ? '▲' : '▼'}
      </button>
      {open && (
        <div style={{ marginTop: 4, display: 'flex', flexDirection: 'column', gap: 2 }}>
          {incidents.map((inc, i) => (
            <div key={i} style={{ fontSize: 10, fontFamily: 'ui-monospace,monospace', color: 'var(--danger)', whiteSpace: 'nowrap' }}>
              {inc.start?.slice(0, 19).replace('T', ' ')} →
              {inc.end ? inc.end.slice(11, 19) : '진행중'}
              {inc.duration_min != null && ` (${inc.duration_min}분)`}
            </div>
          ))}
        </div>
      )}
    </span>
  )
}

export default function AvailabilityPanel() {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(false)
  const [days, setDays]       = useState(7)

  const load = useCallback(async (d) => {
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/availability-report?days=${d}`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) { setData({ report: [], error: String(e) }) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { load(days) }, [days, load])

  const report = data?.report || []

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><div className="card-icon">📈</div> 가용성 리포트</div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {[3, 7, 14, 30].map(d => (
            <button key={d} className={`btn btn-sm${days === d ? ' btn-primary' : ' btn-ghost'}`}
              onClick={() => setDays(d)}>{d}일</button>
          ))}
          <button className="btn btn-ghost btn-sm" onClick={() => load(days)} disabled={loading}>
            {loading ? '…' : '↻'}
          </button>
        </div>
      </div>

      {data?.error && <div style={{ padding: '8px 16px', color: 'var(--danger)', fontSize: 12 }}>⚠ {data.error}</div>}

      <div className="data-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>WAS</th>
              <th>업타임</th>
              <th style={{ textAlign: 'right' }}>총 체크</th>
              <th style={{ textAlign: 'right' }}>정상</th>
              <th style={{ textAlign: 'right' }}>다운</th>
              <th style={{ textAlign: 'right' }}>평균응답(ms)</th>
              <th>장애 목록</th>
              <th style={{ textAlign: 'right' }}>평균복구(분)</th>
            </tr>
          </thead>
          <tbody>
            {report.length === 0 && (
              <tr><td colSpan={8}>
                <div className="empty-state">{loading ? '집계 중…' : `최근 ${days}일 데이터 없음`}</div>
              </td></tr>
            )}
            {report.map(r => (
              <tr key={r.was}>
                <td><strong>{r.was}</strong></td>
                <td style={{ minWidth: 160 }}><UptimeBar pct={r.uptime_pct} /></td>
                <td className="td-num">{r.total_checks.toLocaleString()}</td>
                <td className="td-num" style={{ color: 'var(--success)' }}>{r.up_count.toLocaleString()}</td>
                <td className="td-num" style={{ color: r.down_count > 0 ? 'var(--danger)' : 'var(--fg-subtle)' }}>{r.down_count}</td>
                <td className="td-num">{r.avg_response_ms > 0 ? r.avg_response_ms : '-'}</td>
                <td><IncidentList incidents={r.incidents} /></td>
                <td className="td-num" style={{ color: r.mttr_min != null ? 'var(--warning)' : 'var(--fg-subtle)' }}>
                  {r.mttr_min != null ? r.mttr_min : '-'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {data?.from_ts && (
        <div style={{ padding: '4px 16px 8px', fontSize: 11, color: 'var(--fg-subtle)' }}>
          기간: {data.from_ts.slice(0, 10)} ~ 현재 · 수집: {data.checked?.slice(0, 19).replace('T', ' ')}
        </div>
      )}
    </div>
  )
}
