import { useState, useEffect } from 'react'

const API = import.meta.env.VITE_API_URL || ''

export default function SqlModal({ sqlId, onClose }) {
  const [data, setData]     = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!sqlId) return
    setLoading(true)
    fetch(`${API}/api/sql-detail?sql_id=${encodeURIComponent(sqlId)}`, { cache: 'no-store' })
      .then(r => r.json())
      .then(j => { setData(j); setLoading(false) })
      .catch(e => { setData({ error: String(e) }); setLoading(false) })
  }, [sqlId])

  useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  const sql  = data?.sql  || {}
  const risk = data?.risk || {}
  const plan = data?.plan || ''

  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal-box">
        <div className="modal-header">
          <div className="modal-title">
            🗄️ SQL 상세
            <span style={{fontSize:13,fontWeight:400,color:'var(--fg-muted)',fontFamily:'ui-monospace,monospace'}}>
              {sqlId}
            </span>
          </div>
          <button className="modal-close" onClick={onClose}>✕ 닫기</button>
        </div>

        <div className="modal-scroll">
          <div className="modal-body">
            {loading ? (
              <div className="empty-state"><div className="spinner" style={{margin:'0 auto 12px'}}/><div>SQL 정보 로드 중…</div></div>
            ) : data?.error ? (
              <div style={{padding:20,color:'var(--danger)',background:'var(--danger-bg)',borderRadius:'var(--radius)',border:'1px solid var(--danger-border)'}}>
                ⚠ {data.error}
              </div>
            ) : (
              <>
                {/* KPI */}
                <div className="kpi-grid">
                  {[
                    { label: 'EXECUTIONS',      value: (sql.executions ?? 0).toLocaleString() },
                    { label: 'AVG ELAPSED (s)',  value: sql.avg_elapsed_sec ?? 0,
                      color: sql.avg_elapsed_sec > 1 ? 'var(--warning)' : undefined },
                    { label: 'TOTAL ELAPSED (s)',value: sql.total_elapsed_sec ?? 0,
                      color: sql.total_elapsed_sec > 10 ? 'var(--danger)' : undefined },
                    { label: 'BUFFER GETS',     value: (sql.buffer_gets ?? 0).toLocaleString() },
                    { label: 'DISK READS',      value: (sql.disk_reads ?? 0).toLocaleString() },
                    { label: 'LAST ACTIVE',     value: sql.last_active_time?.split('T')[1]?.slice(0,8) || sql.last_active_time || '-',
                      size: 15 },
                  ].map(k => (
                    <div key={k.label} className="kpi-card">
                      <div className="kpi-label">{k.label}</div>
                      <div className="kpi-value" style={{color:k.color,fontSize:k.size}}>{k.value}</div>
                    </div>
                  ))}
                </div>

                {/* Risk */}
                <div className="modal-section">
                  <div className="modal-section-title">리스크 분석</div>
                  <div className="risk-pills">
                    {(risk.flags?.length > 0)
                      ? risk.flags.map((t, i) => <span key={i} className="risk-pill">⚠ {t}</span>)
                      : <span className="risk-pill ok">✓ 특이 리스크 없음</span>
                    }
                  </div>
                </div>

                {/* SQL Text */}
                <div className="modal-section">
                  <div className="modal-section-title">SQL 텍스트</div>
                  <div className="code-block" style={{color:'var(--console-blue)'}}>{sql.sql_text}</div>
                </div>

                {/* Plan */}
                <div className="modal-section">
                  <div className="modal-section-title">실행 계획</div>
                  <div className="code-block">{plan || '실행계획 없음'}</div>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
