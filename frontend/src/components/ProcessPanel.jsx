import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''
const WAS_LIST = ['was1-1', 'was1-2', 'was2-1', 'was2-2']

export default function ProcessPanel() {
  const [was, setWas]         = useState('was1-1')
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(async (w) => {
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/process-status?was=${encodeURIComponent(w)}`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) { setData({ error: String(e), processes: [] }) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => {
    load(was)
    const t = setInterval(() => load(was), 30000)
    return () => clearInterval(t)
  }, [was, load])

  const d = data || {}
  const procs = d.processes || []

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><div className="card-icon">⚙️</div> 프로세스 모니터링</div>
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
      ) : procs.length === 0 ? (
        <div className="empty-state">실행 중인 Java/Weblogic 프로세스 없음</div>
      ) : (
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>PID</th><th>CPU%</th><th>MEM%</th>
                <th>RSS(MB)</th><th>VSZ(MB)</th>
                <th>상태</th><th>시작</th><th>시간</th><th>명령어</th>
              </tr>
            </thead>
            <tbody>
              {procs.map((p, i) => (
                <tr key={i}>
                  <td className="td-num" style={{ fontFamily: 'ui-monospace,monospace', fontSize: 11 }}>{p.pid}</td>
                  <td className="td-num">
                    <span style={{ color: parseFloat(p.cpu) > 50 ? 'var(--danger)' : parseFloat(p.cpu) > 20 ? 'var(--warning)' : 'var(--fg)', fontWeight: parseFloat(p.cpu) > 20 ? 600 : 400 }}>
                      {p.cpu}%
                    </span>
                  </td>
                  <td className="td-num">
                    <span style={{ color: parseFloat(p.mem) > 50 ? 'var(--danger)' : parseFloat(p.mem) > 30 ? 'var(--warning)' : 'var(--fg)' }}>
                      {p.mem}%
                    </span>
                  </td>
                  <td className="td-num">{p.rss_mb?.toLocaleString()}</td>
                  <td className="td-num" style={{ color: 'var(--fg-subtle)' }}>{p.vsz_mb?.toLocaleString()}</td>
                  <td style={{ fontSize: 11, fontFamily: 'ui-monospace,monospace' }}>{p.stat}</td>
                  <td style={{ fontSize: 11, color: 'var(--fg-muted)' }}>{p.start}</td>
                  <td style={{ fontSize: 11, fontFamily: 'ui-monospace,monospace', color: 'var(--fg-muted)' }}>{p.time}</td>
                  <td style={{ fontSize: 11, color: 'var(--fg-subtle)', maxWidth: 280, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                      title={p.command}>
                    {p.command}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {d.checked && (
        <div style={{ padding: '4px 16px 8px', fontSize: 11, color: 'var(--fg-subtle)' }}>
          host: {d.host} · 수집: {d.checked}
        </div>
      )}
    </div>
  )
}
