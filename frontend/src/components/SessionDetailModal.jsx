import { useState, useEffect } from 'react'

const API = import.meta.env.VITE_API_URL || ''

function InfoRow({ label, value, color, mono }) {
  if (!value && value !== 0) return null
  return (
    <div className="sdet-row">
      <span className="sdet-label">{label}</span>
      <span className="sdet-value" style={{ color, fontFamily: mono ? 'ui-monospace,monospace' : undefined }}>
        {value}
      </span>
    </div>
  )
}

export default function SessionDetailModal({ sid, onClose }) {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(true)
  const [tab, setTab]         = useState('info')

  useEffect(() => {
    if (!sid) return
    setLoading(true)
    setTab('info')
    fetch(`${API}/api/oracle-session-detail?sid=${encodeURIComponent(sid)}`, { cache: 'no-store' })
      .then(r => r.json())
      .then(j => { setData(j); setLoading(false) })
      .catch(e => { setData({ error: String(e) }); setLoading(false) })
  }, [sid])

  useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  const sess = data?.session || {}
  const sql  = data?.sql     || {}
  const prev = data?.prev_sql || {}

  const statusColor = sess.status === 'ACTIVE' ? 'var(--success)' : 'var(--fg-muted)'
  const hasSql      = !!sql.sql_fulltext
  const hasPrev     = !!prev.sql_fulltext
  const hasPlan     = !!data?.plan_text

  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal-box" style={{ maxWidth: 780 }}>
        <div className="modal-header">
          <div className="modal-title">
            🔗 세션 상세
            <span style={{ fontSize: 13, fontWeight: 400, color: 'var(--fg-muted)', fontFamily: 'ui-monospace,monospace' }}>
              &nbsp;SID {sid}
            </span>
            {sess.status && (
              <span className={`status-badge ${sess.status === 'ACTIVE' ? 'up' : ''}`} style={{ marginLeft: 8, fontSize: 11 }}>
                {sess.status}
              </span>
            )}
          </div>
          <button className="modal-close" onClick={onClose}>✕ 닫기</button>
        </div>

        <div className="modal-scroll">
          <div className="modal-body">
            {loading ? (
              <div className="empty-state">
                <div className="spinner" style={{ margin: '0 auto 12px' }} />
                <div>세션 정보 로드 중…</div>
              </div>
            ) : data?.error ? (
              <div style={{ padding: 20, color: 'var(--danger)', background: 'var(--danger-bg)', borderRadius: 'var(--radius)', border: '1px solid var(--danger-border)' }}>
                ⚠ {data.error}
              </div>
            ) : (
              <>
                {/* Sub-tabs */}
                <div className="history-tabs" style={{ marginBottom: 0 }}>
                  <button className={`history-tab${tab === 'info' ? ' active' : ''}`} onClick={() => setTab('info')}>
                    세션 정보
                  </button>
                  <button className={`history-tab${tab === 'sql' ? ' active' : ''}`} onClick={() => setTab('sql')}
                    disabled={!hasSql} style={{ opacity: hasSql ? 1 : 0.4 }}>
                    현재 SQL {hasSql ? '' : '(없음)'}
                  </button>
                  <button className={`history-tab${tab === 'plan' ? ' active' : ''}`} onClick={() => setTab('plan')}
                    disabled={!hasPlan} style={{ opacity: hasPlan ? 1 : 0.4 }}>
                    실행 계획 {hasPlan ? '' : '(없음)'}
                  </button>
                  {hasPrev && (
                    <button className={`history-tab${tab === 'prev' ? ' active' : ''}`} onClick={() => setTab('prev')}>
                      이전 SQL
                    </button>
                  )}
                </div>

                {/* 세션 정보 */}
                {tab === 'info' && (
                  <div className="sdet-panel">
                    <div className="sdet-section">
                      <div className="sdet-section-title">세션</div>
                      <InfoRow label="SID / Serial#" value={`${sess.sid} / ${sess.serial_num}`} mono />
                      <InfoRow label="사용자"        value={sess.username} />
                      <InfoRow label="상태"          value={sess.status}  color={statusColor} />
                      <InfoRow label="Wait State"    value={sess.state} />
                      <InfoRow label="대기 이벤트"   value={sess.event}   color={sess.wait_class !== 'Idle' ? 'var(--warning)' : undefined} />
                      <InfoRow label="Wait Class"    value={sess.wait_class} />
                      <InfoRow label="유휴 시간(s)"  value={sess.last_call_et} />
                      <InfoRow label="Logon Time"    value={sess.logon_time} mono />
                    </div>
                    <div className="sdet-section">
                      <div className="sdet-section-title">클라이언트</div>
                      <InfoRow label="Machine"     value={sess.machine} />
                      <InfoRow label="Program"     value={sess.program} />
                      <InfoRow label="Module"      value={sess.module} />
                      <InfoRow label="Action"      value={sess.action} />
                      <InfoRow label="Client Info" value={sess.client_info} />
                    </div>
                    {sess.blocking_session && (
                      <div className="sdet-section">
                        <div className="sdet-section-title" style={{ color: 'var(--danger)' }}>🔒 블로킹 세션</div>
                        <InfoRow label="Blocking SID"    value={sess.blocking_session} color="var(--danger)" />
                        <InfoRow label="Blocking Status" value={sess.blocking_session_status} />
                      </div>
                    )}
                    {(sess.sql_id || sess.prev_sql_id) && (
                      <div className="sdet-section">
                        <div className="sdet-section-title">SQL ID</div>
                        <InfoRow label="현재 SQL_ID" value={sess.sql_id || '(없음)'} mono />
                        <InfoRow label="이전 SQL_ID" value={sess.prev_sql_id || '-'}  mono />
                      </div>
                    )}
                  </div>
                )}

                {/* 현재 SQL */}
                {tab === 'sql' && (
                  <div className="sdet-panel">
                    <div className="sdet-section">
                      <div className="sdet-section-title">실행 통계</div>
                      <InfoRow label="SQL_ID"        value={sess.sql_id} mono />
                      <InfoRow label="실행 횟수"     value={(sql.executions ?? 0).toLocaleString()} />
                      <InfoRow label="총 소요(s)"    value={sql.elapsed_sec}
                        color={sql.elapsed_sec > 10 ? 'var(--danger)' : sql.elapsed_sec > 3 ? 'var(--warning)' : undefined} />
                      <InfoRow label="평균 소요(s)"  value={sql.avg_elapsed_sec}
                        color={sql.avg_elapsed_sec > 1 ? 'var(--warning)' : undefined} />
                      <InfoRow label="Buffer Gets"   value={(sql.buffer_gets ?? 0).toLocaleString()} />
                      <InfoRow label="Disk Reads"    value={(sql.disk_reads ?? 0).toLocaleString()} />
                      <InfoRow label="Rows Processed" value={(sql.rows_processed ?? 0).toLocaleString()} />
                    </div>
                    <div className="modal-section" style={{ marginTop: 16 }}>
                      <div className="modal-section-title">SQL 텍스트</div>
                      <div className="code-block" style={{ color: 'var(--console-blue)', maxHeight: 320, overflowY: 'auto' }}>
                        {sql.sql_fulltext || '(SQL 텍스트 없음)'}
                      </div>
                    </div>
                  </div>
                )}

                {/* 실행 계획 */}
                {tab === 'plan' && (
                  <div className="sdet-panel">
                    <div className="modal-section">
                      <div className="modal-section-title">실행 계획 (v$sql_plan)</div>
                      <div className="code-block" style={{ maxHeight: 420, overflowY: 'auto', fontSize: 11 }}>
                        {data.plan_text || '실행 계획 없음'}
                      </div>
                    </div>
                  </div>
                )}

                {/* 이전 SQL */}
                {tab === 'prev' && (
                  <div className="sdet-panel">
                    <div className="sdet-section">
                      <div className="sdet-section-title">이전 SQL 통계</div>
                      <InfoRow label="SQL_ID"       value={sess.prev_sql_id} mono />
                      <InfoRow label="실행 횟수"    value={(prev.executions ?? 0).toLocaleString()} />
                      <InfoRow label="총 소요(s)"   value={prev.elapsed_sec} />
                      <InfoRow label="평균 소요(s)" value={prev.avg_elapsed_sec} />
                      <InfoRow label="Buffer Gets"  value={(prev.buffer_gets ?? 0).toLocaleString()} />
                      <InfoRow label="Disk Reads"   value={(prev.disk_reads ?? 0).toLocaleString()} />
                    </div>
                    <div className="modal-section" style={{ marginTop: 16 }}>
                      <div className="modal-section-title">이전 SQL 텍스트</div>
                      <div className="code-block" style={{ color: 'var(--console-blue)', maxHeight: 320, overflowY: 'auto' }}>
                        {prev.sql_fulltext || '(없음)'}
                      </div>
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
