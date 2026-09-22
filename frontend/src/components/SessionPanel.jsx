import { useState, useEffect, useCallback } from 'react'
import SessionDetailModal from './SessionDetailModal.jsx'
import OracleDbStatusPanel from './OracleDbStatusPanel.jsx'

const API = import.meta.env.VITE_API_URL || ''

function LockHistory() {
  const [hours, setHours]   = useState(24)
  const [lockData, setLockData] = useState(null)
  const [loading, setLoading]  = useState(false)

  const load = useCallback(async (h) => {
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/oracle-lock-history?hours=${h}&limit=200`, { cache: 'no-store' })
      setLockData(await r.json())
    } catch (e) { setLockData({ events: [], error: String(e) }) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { load(hours) }, [hours, load])

  const events = lockData?.events || []
  return (
    <div>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '8px 16px', borderBottom: '1px solid var(--border)' }}>
        <span style={{ fontSize: 12, color: 'var(--fg-muted)' }}>조회 범위</span>
        {[6, 24, 72].map(h => (
          <button key={h} className={`btn btn-sm${hours === h ? ' btn-primary' : ' btn-ghost'}`}
            onClick={() => setHours(h)}>{h}시간</button>
        ))}
        <button className="btn btn-ghost btn-sm" onClick={() => load(hours)} disabled={loading}>{loading ? '…' : '↻'}</button>
        <span style={{ marginLeft: 'auto', fontSize: 11, color: 'var(--fg-subtle)' }}>
          총 {lockData?.total ?? 0}건
        </span>
      </div>
      {lockData?.error && <div style={{ padding: '8px 16px', color: 'var(--danger)', fontSize: 12 }}>⚠ {lockData.error}</div>}
      <div className="data-table-wrap">
        <table className="data-table">
          <thead>
            <tr><th>시간</th><th>SID</th><th>사용자</th><th>대기 이벤트</th><th>Wait Class</th><th>대기(초)</th><th>Blocking SID</th><th>Machine</th></tr>
          </thead>
          <tbody>
            {events.length === 0 && (
              <tr><td colSpan={8}><div className="empty-state">{loading ? '로드 중…' : `최근 ${hours}시간 Lock 이력 없음`}</div></td></tr>
            )}
            {events.map((e, i) => (
              <tr key={i}>
                <td style={{ fontSize: 11, fontFamily: 'ui-monospace,monospace', whiteSpace: 'nowrap' }}>{e.ts?.slice(0, 19).replace('T', ' ')}</td>
                <td className="td-num">{e.sid}</td>
                <td><strong>{e.username}</strong></td>
                <td style={{ fontSize: 11, color: 'var(--warning)', maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{e.event || '-'}</td>
                <td style={{ fontSize: 11 }}>{e.wait_class || '-'}</td>
                <td className="td-num" style={{ color: 'var(--danger)', fontWeight: 600 }}>{e.wait_sec ?? '-'}</td>
                <td className="td-num" style={{ color: e.blocking_session ? 'var(--danger)' : 'var(--fg-subtle)' }}>{e.blocking_session || '-'}</td>
                <td style={{ fontSize: 11, color: 'var(--fg-subtle)' }}>{e.machine || '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function SessionPanel() {
  const [data, setData]         = useState({ sessions: [], waiting: [], total_active: 0, total_waiting: 0 })
  const [tsData, setTsData]     = useState({ tablespaces: [] })
  const [loading, setLoading]   = useState(false)
  const [tab, setTab]           = useState('active')
  const [detailSid, setDetailSid] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [sess, ts] = await Promise.all([
        fetch(`${API}/api/oracle-sessions`, { cache: 'no-store' }).then(r => r.json()),
        fetch(`${API}/api/oracle-tablespace`, { cache: 'no-store' }).then(r => r.json()),
      ])
      setData(sess)
      setTsData(ts)
    } catch (e) { console.error(e) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => {
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [load])

  return (
    <>
      <div className="card">
        <div className="card-header">
          <div className="card-title"><div className="card-icon">🔗</div> Oracle 세션</div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {data.error && <span style={{ color: 'var(--danger)', fontSize: 12 }}>⚠ {data.error}</span>}
            <span style={{ fontSize: 12, color: 'var(--fg-muted)' }}>mode: {data.mode || '-'}</span>
            <button className="btn btn-ghost btn-sm" onClick={load} disabled={loading}>
              {loading ? '…' : '↻ 새로고침'}
            </button>
          </div>
        </div>

        {/* Summary */}
        <div className="session-summary">
          <div className="session-stat">
            <span className="session-stat-val" style={{ color: 'var(--info)' }}>{data.total_active}</span>
            <span className="session-stat-label">활성 세션</span>
          </div>
          <div className="session-stat">
            <span className="session-stat-val" style={{ color: data.total_waiting > 0 ? 'var(--warning)' : 'var(--fg-subtle)' }}>
              {data.total_waiting}
            </span>
            <span className="session-stat-label">대기 세션</span>
          </div>
          <div style={{ fontSize: 11, color: 'var(--fg-subtle)', marginLeft: 'auto' }}>{data.updated}</div>
        </div>

        {/* Sub-tabs */}
        <div className="history-tabs">
          <button className={`history-tab${tab === 'active' ? ' active' : ''}`} onClick={() => setTab('active')}>
            활성 세션 <span className="history-badge">{data.total_active}</span>
          </button>
          <button className={`history-tab${tab === 'wait' ? ' active' : ''}`} onClick={() => setTab('wait')}>
            대기/Lock <span className="history-badge" style={{ background: data.total_waiting > 0 ? 'var(--warning)' : undefined }}>
              {data.total_waiting}
            </span>
          </button>
          <button className={`history-tab${tab === 'ts' ? ' active' : ''}`} onClick={() => setTab('ts')}>
            Tablespace <span className="history-badge">{tsData.tablespaces?.length || 0}</span>
          </button>
          <button className={`history-tab${tab === 'locklog' ? ' active' : ''}`} onClick={() => setTab('locklog')}>
            Lock 이력
          </button>
          <button className={`history-tab${tab === 'dbstatus' ? ' active' : ''}`} onClick={() => setTab('dbstatus')}>
            DB 상태
          </button>
        </div>

        {tab === 'active' && (
          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr><th>SID</th><th>사용자</th><th>상태</th><th>대기 이벤트</th><th>유휴(분)</th><th>Machine</th></tr>
              </thead>
              <tbody>
                {(data.sessions || []).length === 0 && (
                  <tr><td colSpan={6}><div className="empty-state">{data.error ? '조회 실패' : '활성 세션 없음'}</div></td></tr>
                )}
                {(data.sessions || []).map((s, i) => (
                  <tr key={i}>
                    <td className="td-num">
                      <button className="td-link" onClick={() => setDetailSid(s.sid)} title="세션 상세 / 현재 SQL 보기">
                        {s.sid}
                      </button>
                    </td>
                    <td><strong>{s.username}</strong></td>
                    <td>
                      <span className={`status-badge ${s.status === 'ACTIVE' ? 'up' : ''}`} style={{ fontSize: 10 }}>
                        {s.status}
                      </span>
                    </td>
                    <td style={{ fontSize: 11, color: 'var(--fg-muted)', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {s.event || '-'}
                    </td>
                    <td className="td-num">{s.idle_min ?? '-'}</td>
                    <td style={{ fontSize: 11, color: 'var(--fg-subtle)' }}>{s.machine || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === 'wait' && (
          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr><th>SID</th><th>사용자</th><th>대기 이벤트</th><th>Wait Class</th><th>대기(초)</th></tr>
              </thead>
              <tbody>
                {(data.waiting || []).length === 0 && (
                  <tr><td colSpan={5}><div className="empty-state">대기 세션 없음</div></td></tr>
                )}
                {(data.waiting || []).map((s, i) => (
                  <tr key={i}>
                    <td className="td-num">
                      <button className="td-link" onClick={() => setDetailSid(s.sid)} title="세션 상세 / 현재 SQL 보기"
                        style={{ color: 'var(--danger)' }}>
                        {s.sid}
                      </button>
                    </td>
                    <td><strong>{s.username}</strong></td>
                    <td style={{ color: 'var(--warning)', fontSize: 12 }}>{s.event || '-'}</td>
                    <td style={{ fontSize: 11 }}>{s.wait_class || '-'}</td>
                    <td className="td-num" style={{ color: 'var(--danger)', fontWeight: 600 }}>{s.wait_sec ?? '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === 'ts' && (
          <div className="card-body-pad">
            {tsData.error && <div style={{ color: 'var(--danger)', fontSize: 12, marginBottom: 12 }}>⚠ {tsData.error}</div>}
            {(tsData.tablespaces || []).length === 0 && !tsData.error && (
              <div className="empty-state">Tablespace 정보 없음 (DBA_DATA_FILES 조회 권한 필요)</div>
            )}
            <div className="ts-list">
              {(tsData.tablespaces || []).map((ts, i) => {
                const pct = ts.used_pct ?? 0
                const cls = pct >= 85 ? 'danger' : pct >= 70 ? 'warn' : ''
                return (
                  <div key={i} className="ts-item">
                    <div className="ts-item-header">
                      <span className="ts-name">{ts.tablespace_name}</span>
                      <span className="ts-usage">{ts.used_mb} / {ts.total_mb} MB</span>
                      <span className={`ts-pct ${cls}`}>{pct}%</span>
                    </div>
                    <div className="resource-gauge-track">
                      <div
                        className={`resource-gauge-fill ${cls}`}
                        style={{ width: `${Math.min(pct, 100)}%` }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )}

        {tab === 'locklog' && <LockHistory />}
        {tab === 'dbstatus' && <OracleDbStatusPanel />}
      </div>

      {detailSid != null && (
        <SessionDetailModal sid={detailSid} onClose={() => setDetailSid(null)} />
      )}
    </>
  )
}
