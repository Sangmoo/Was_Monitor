import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

const RESULT_META = {
  'success':  { cls: 'up',      label: '성공' },
  'failed':   { cls: 'down',    label: '실패' },
  'error':    { cls: 'down',    label: '오류' },
  '진행중':   { cls: 'warn',    label: '진행중' },
}

export default function ActionHistoryPanel() {
  const [data, setData]       = useState({ actions: [], total: 0 })
  const [loading, setLoading] = useState(false)
  const [wasFilter, setWasFilter] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const qs = wasFilter ? `&was=${encodeURIComponent(wasFilter)}` : ''
      const r = await fetch(`${API}/api/action-history?limit=100${qs}`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [wasFilter])

  useEffect(() => { load() }, [load])

  const actions = data.actions || []

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><div className="card-icon">📋</div> WAS 작업 이력</div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select className="form-select" value={wasFilter} onChange={e => setWasFilter(e.target.value)}>
            <option value="">전체 WAS</option>
            <option value="was1-1">was1-1</option>
            <option value="was1-2">was1-2</option>
            <option value="was2-1">was2-1</option>
            <option value="was2-2">was2-2</option>
          </select>
          <button className="btn btn-ghost btn-sm" onClick={load} disabled={loading}>
            {loading ? '…' : '↻ 새로고침'}
          </button>
          <span style={{ fontSize: 11, color: 'var(--fg-subtle)' }}>총 {data.total}건</span>
        </div>
      </div>

      {data.error && <div style={{ padding: '8px 16px', color: 'var(--danger)', fontSize: 12 }}>⚠ {data.error}</div>}

      <div className="data-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>시각</th>
              <th>WAS</th>
              <th>작업</th>
              <th>요청 IP</th>
              <th>결과</th>
              <th>소요(초)</th>
              <th>Exit</th>
            </tr>
          </thead>
          <tbody>
            {actions.length === 0 && (
              <tr><td colSpan={7}><div className="empty-state">{loading ? '로드 중…' : '작업 이력 없음'}</div></td></tr>
            )}
            {actions.map((a) => {
              const meta = RESULT_META[a.result] || { cls: '', label: a.result }
              return (
                <tr key={a.id}>
                  <td style={{ fontSize: 11, fontFamily: 'ui-monospace,monospace', whiteSpace: 'nowrap' }}>
                    {a.ts?.slice(0, 19).replace('T', ' ')}
                  </td>
                  <td><strong>{a.was}</strong></td>
                  <td>
                    <span className={`action-badge action-${(a.action || '').toLowerCase()}`}>
                      {a.action}
                    </span>
                  </td>
                  <td style={{ fontFamily: 'ui-monospace,monospace', fontSize: 12 }}>
                    {a.client_ip || '-'}
                  </td>
                  <td>
                    <span className={`status-badge ${meta.cls}`} style={{ fontSize: 10 }}>
                      {meta.label}
                    </span>
                  </td>
                  <td className="td-num">{a.duration_sec != null ? a.duration_sec : '-'}</td>
                  <td className="td-num" style={{ color: a.exit_code === 0 ? 'var(--success)' : a.exit_code != null ? 'var(--danger)' : 'var(--fg-subtle)' }}>
                    {a.exit_code != null ? a.exit_code : '-'}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
