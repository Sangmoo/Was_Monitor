import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

const WAS_NAMES = ['', 'was1-1', 'was1-2', 'was2-1', 'was2-2']

export default function HistoryPanel() {
  const [data, setData]         = useState({ was: [], oom: [] })
  const [trendData, setTrendData] = useState({ history: [] })
  const [loading, setLoading]   = useState(false)
  const [tab, setTab]           = useState('was')

  // 필터 상태
  const [filterWas,  setFilterWas]  = useState('')
  const [filterFrom, setFilterFrom] = useState('')
  const [filterTo,   setFilterTo]   = useState('')

  const buildQuery = useCallback(() => {
    const p = new URLSearchParams({ limit: '200' })
    if (filterWas)  p.set('was',  filterWas)
    if (filterFrom) p.set('from', filterFrom)
    if (filterTo)   p.set('to',   filterTo)
    return p.toString()
  }, [filterWas, filterFrom, filterTo])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [hist, trend] = await Promise.all([
        fetch(`${API}/api/history?${buildQuery()}`, { cache: 'no-store' }).then(r => r.json()),
        fetch(`${API}/api/top-sql-history?limit=60`, { cache: 'no-store' }).then(r => r.json()),
      ])
      setData(hist)
      setTrendData(trend)
    } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [buildQuery])

  useEffect(() => {
    load()
    const t = setInterval(load, 60000)
    return () => clearInterval(t)
  }, [load])

  // Top SQL 추이: sql_id별로 그룹
  const sqlTrendMap = {}
  ;(trendData.history || []).forEach(r => {
    if (!sqlTrendMap[r.sql_id]) sqlTrendMap[r.sql_id] = []
    sqlTrendMap[r.sql_id].push(r)
  })

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><div className="card-icon">📅</div> 상태 이력</div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="btn btn-ghost btn-sm" onClick={load} disabled={loading}>
            {loading ? '…' : '↻ 새로고침'}
          </button>
          <a className="btn btn-ghost btn-sm" href={`${API}/api/export/was-history.csv`} download>⬇ WAS CSV</a>
          <a className="btn btn-ghost btn-sm" href={`${API}/api/export/oom-history.csv`} download>⬇ OOM CSV</a>
        </div>
      </div>

      {/* 필터 바 */}
      <div className="history-filter-bar">
        <label>WAS</label>
        <select className="form-select" value={filterWas} onChange={e => setFilterWas(e.target.value)}>
          {WAS_NAMES.map(n => <option key={n} value={n}>{n || '전체'}</option>)}
        </select>
        <label>시작일</label>
        <input className="form-input" type="date" value={filterFrom} onChange={e => setFilterFrom(e.target.value)} />
        <label>종료일</label>
        <input className="form-input" type="date" value={filterTo}   onChange={e => setFilterTo(e.target.value)}   />
        <button className="btn btn-ghost btn-sm" onClick={() => { setFilterWas(''); setFilterFrom(''); setFilterTo('') }}>
          ✕ 초기화
        </button>
      </div>

      {/* Sub-tabs */}
      <div className="history-tabs">
        <button className={`history-tab${tab === 'was' ? ' active' : ''}`} onClick={() => setTab('was')}>
          WAS 이벤트 <span className="history-badge">{data.was?.length || 0}</span>
        </button>
        <button className={`history-tab${tab === 'oom' ? ' active' : ''}`} onClick={() => setTab('oom')}>
          OOM 이벤트 <span className="history-badge">{data.oom?.length || 0}</span>
        </button>
        <button className={`history-tab${tab === 'sql' ? ' active' : ''}`} onClick={() => setTab('sql')}>
          Top SQL 추이 <span className="history-badge">{Object.keys(sqlTrendMap).length}</span>
        </button>
      </div>

      {tab === 'was' && (
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>시각</th><th>WAS</th><th>상태 변화</th><th>HTTP</th><th>오류</th></tr>
            </thead>
            <tbody>
              {(data.was || []).length === 0 && (
                <tr><td colSpan={5}><div className="empty-state">이벤트 없음 (상태 변화 시 자동 기록)</div></td></tr>
              )}
              {(data.was || []).map((r, i) => (
                <tr key={i}>
                  <td className="td-mono" style={{ whiteSpace: 'nowrap' }}>{r.ts}</td>
                  <td><strong>{r.was}</strong></td>
                  <td>
                    <span className={`status-badge ${r.status === 'up' ? 'up' : 'down'}`}>
                      {r.status === 'up' ? '↑ 복구' : '↓ 중지'}
                    </span>
                  </td>
                  <td className="td-num">{r.http_code >= 0 ? r.http_code : '-'}</td>
                  <td style={{ fontSize: 11, color: 'var(--fg-muted)', maxWidth: 300, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {r.error || '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'oom' && (
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>시각</th><th>WAS</th><th>로그 라인</th></tr>
            </thead>
            <tbody>
              {(data.oom || []).length === 0 && (
                <tr><td colSpan={3}><div className="empty-state">OOM 이벤트 없음</div></td></tr>
              )}
              {(data.oom || []).map((r, i) => (
                <tr key={i}>
                  <td className="td-mono" style={{ whiteSpace: 'nowrap' }}>{r.ts}</td>
                  <td><strong>{r.was}</strong></td>
                  <td style={{ fontSize: 11, fontFamily: 'monospace', color: 'var(--warning)' }}>
                    {r.line || '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'sql' && (
        <div className="card-body-pad">
          {Object.keys(sqlTrendMap).length === 0 && (
            <div className="empty-state">Top SQL 수집 이력 없음 (5분 주기 수집 후 표시)</div>
          )}
          {Object.entries(sqlTrendMap).map(([sqlId, rows]) => {
            const maxElapsed = Math.max(...rows.map(r => r.total_elapsed_sec || 0), 0.001)
            return (
              <div key={sqlId} className="sql-trend-item">
                <div className="sql-trend-header">
                  <span className="sql-trend-id">{sqlId}</span>
                  <span className="sql-trend-meta">
                    최근 총소요: <strong>{rows[rows.length - 1]?.total_elapsed_sec ?? '-'}s</strong>
                    &nbsp;·&nbsp;실행수: <strong>{rows[rows.length - 1]?.executions ?? '-'}</strong>
                    &nbsp;·&nbsp;수집 {rows.length}회
                  </span>
                </div>
                <div className="sql-trend-bars">
                  {rows.map((r, i) => {
                    const h = Math.round((r.total_elapsed_sec || 0) / maxElapsed * 40)
                    const color = r.total_elapsed_sec > 10 ? 'var(--danger)' : r.total_elapsed_sec > 3 ? 'var(--warning)' : 'var(--success)'
                    return (
                      <div key={i} className="sql-trend-bar-wrap"
                        title={`${r.ts?.split('T')[1]?.slice(0,5) || r.ts}\n총소요: ${r.total_elapsed_sec}s\n실행수: ${r.executions}`}>
                        <div className="sql-trend-bar" style={{ height: Math.max(h, 2), background: color }} />
                      </div>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
