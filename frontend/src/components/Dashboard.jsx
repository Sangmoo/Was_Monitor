import { useState, useEffect, useCallback, useRef } from 'react'
import ResourcePanel from './ResourcePanel.jsx'
import HotBackupCheckPanel from './HotBackupCheckPanel.jsx'
import ProcessPanel from './ProcessPanel.jsx'
import DiskPanel from './DiskPanel.jsx'
import AvailabilityPanel from './AvailabilityPanel.jsx'
import MariaDbPanel from './MariaDbPanel.jsx'
import RestartAllModal from './RestartAllModal.jsx'

const API = import.meta.env.VITE_API_URL || ''

async function jget(url) {
  const r = await fetch(API + url, { cache: 'no-store' })
  return r.json()
}

// ─── 패널 설정 ─────────────────────────────────────────────────────────────
const DEFAULT_PANELS = [
  { id: 'was',          label: 'WAS 상태',         visible: true },
  { id: 'apache',       label: 'Apache 헬스체크',   visible: true },
  { id: 'topsql',       label: 'Top SQL',           visible: true },
  { id: 'resource',     label: '시스템 리소스',      visible: true },
  { id: 'process',      label: '프로세스 모니터링',  visible: true },
  { id: 'disk',         label: '디스크 모니터링',    visible: true },
  { id: 'availability', label: '가용성 리포트',      visible: true },
  { id: 'hotbackup',    label: 'HotBackup Check',   visible: true },
  { id: 'mariadb',      label: 'MariaDB',           visible: true },
]
const STORAGE_KEY = 'was-dashboard-panels-v1'

function loadPanels() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null')
    if (!Array.isArray(saved)) return DEFAULT_PANELS
    // Keep saved order/visibility; append any new default panels
    // 구버전 'oom' 패널 자리는 'apache' 패널로 대체 (위치/표시 여부 유지)
    const migrated = saved.map(s => s.id === 'oom' ? { ...s, id: 'apache', label: 'Apache 헬스체크' } : s)
    const merged = migrated.filter(s => DEFAULT_PANELS.find(d => d.id === s.id))
    DEFAULT_PANELS.forEach(d => {
      if (!merged.find(m => m.id === d.id)) merged.push({ ...d })
    })
    return merged
  } catch { return [...DEFAULT_PANELS] }
}

// ─── 커스터마이즈 모달 ──────────────────────────────────────────────────────
function CustomizeModal({ panels, onChange, onClose }) {
  const [list, setList] = useState(panels)
  const dragIdx = useRef(null)

  const toggleVisible = (id) =>
    setList(prev => prev.map(p => p.id === id ? { ...p, visible: !p.visible } : p))

  const onDragStart = (i) => { dragIdx.current = i }
  const onDragOver  = (e, i) => {
    e.preventDefault()
    if (dragIdx.current === null || dragIdx.current === i) return
    setList(prev => {
      const next = [...prev]
      const [removed] = next.splice(dragIdx.current, 1)
      next.splice(i, 0, removed)
      dragIdx.current = i
      return next
    })
  }
  const onDragEnd = () => { dragIdx.current = null }

  useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal-box" style={{ maxWidth: 360 }}>
        <div className="modal-header">
          <div className="modal-title"><span>⚙️</span> 대시보드 패널 설정</div>
          <button className="modal-close" onClick={onClose}>✕ 닫기</button>
        </div>
        <div className="modal-body" style={{ padding: '12px 16px' }}>
          <p style={{ fontSize: 12, color: 'var(--fg-muted)', marginBottom: 12 }}>
            드래그로 순서 변경 · 토글로 표시/숨김
          </p>
          <div className="customize-list">
            {list.map((p, i) => (
              <div
                key={p.id}
                className="customize-item"
                draggable
                onDragStart={() => onDragStart(i)}
                onDragOver={e => onDragOver(e, i)}
                onDragEnd={onDragEnd}
              >
                <span className="customize-drag" title="드래그하여 순서 변경">⠿</span>
                <span className="customize-label">{p.label}</span>
                <label className="toggle-switch">
                  <input type="checkbox" checked={p.visible} onChange={() => toggleVisible(p.id)} />
                  <span className="toggle-track" />
                </label>
              </div>
            ))}
          </div>
          <div style={{ marginTop: 16, display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
            <button className="btn btn-ghost btn-sm" onClick={onClose}>취소</button>
            <button className="btn btn-primary btn-sm" onClick={() => { onChange(list); onClose() }}>저장</button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── 서브 컴포넌트 ──────────────────────────────────────────────────────────
function Sparkline({ points }) {
  if (!points || points.length < 2) return null
  const W = 72, H = 22, pad = 2
  const vals = points.map(p => Math.max(p.response_ms ?? 0, 0))
  const maxV = Math.max(...vals, 1)
  const coords = vals.map((v, i) => {
    const x = pad + (i / (vals.length - 1)) * (W - 2 * pad)
    const y = (H - pad) - (v / maxV) * (H - 2 * pad)
    return `${x.toFixed(1)},${y.toFixed(1)}`
  })
  const last = points[points.length - 1]
  const color = last?.up ? 'var(--success)' : 'var(--danger)'
  const lastMs = last?.response_ms ?? -1
  return (
    <div className="sparkline-wrap" title={`응답시간 추이 (최근 ${points.length}회)\n최근: ${lastMs >= 0 ? lastMs + 'ms' : 'N/A'}`}>
      <svg width={W} height={H}>
        <polyline points={coords.join(' ')} fill="none" stroke={color} strokeWidth="1.5" strokeLinejoin="round" />
      </svg>
      {lastMs >= 0 && <span className="sparkline-val" style={{ color }}>{lastMs}ms</span>}
    </div>
  )
}

function SummaryStats({ wasList, apache }) {
  const up   = (wasList || []).filter(x => x.wasUp).length
  const down = (wasList || []).filter(x => !x.wasUp).length
  const total = (wasList || []).length
  const apUp    = apache?.upCount ?? 0
  const apTotal = apache?.total ?? 0
  const apOk    = apTotal > 0 && apUp === apTotal
  return (
    <div className="stats-row">
      <div className="stat-card">
        <div className="stat-icon-wrap up">🟢</div>
        <div>
          <div className="stat-value up">{up}<span style={{fontSize:14,fontWeight:500,color:'var(--fg-subtle)'}}> / {total}</span></div>
          <div className="stat-label">정상 운영</div>
          <div className="stat-interval">30초마다 수집</div>
        </div>
      </div>
      <div className="stat-card">
        <div className="stat-icon-wrap down">🔴</div>
        <div>
          <div className="stat-value down">{down}<span style={{fontSize:14,fontWeight:500,color:'var(--fg-subtle)'}}> / {total}</span></div>
          <div className="stat-label">중지 / 응답없음</div>
        </div>
      </div>
      <div className="stat-card">
        <div className={`stat-icon-wrap ${apOk ? 'up' : 'down'}`}>🌐</div>
        <div>
          <div className={`stat-value ${apOk ? 'up' : 'down'}`}>{apUp}<span style={{fontSize:14,fontWeight:500,color:'var(--fg-subtle)'}}> / {apTotal}</span></div>
          <div className="stat-label">Apache 80/443</div>
          <div className="stat-interval">{apache?.interval || 5}초마다 수집</div>
        </div>
      </div>
      <div className="stat-card">
        <div className="stat-icon-wrap info">⚡</div>
        <div>
          <div className="stat-value info" style={{fontSize:18,letterSpacing:-.5}}>Top 5</div>
          <div className="stat-label">Heavy SQL</div>
          <div className="stat-interval">5분마다 수집</div>
        </div>
      </div>
    </div>
  )
}

function WasItem({ x, trend, onOpenWas }) {
  const [confirmAction, setConfirmAction] = useState(null) // 'STOP' | 'KILL' | null
  const timeStr = x.checked ? x.checked.split('T')[1]?.slice(0, 8) : ''
  return (
    <div className={`was-item ${x.wasUp ? 'item-up' : 'item-down'}`}>
      <div className="was-accent-bar" />
      <span className={`status-dot ${x.wasUp ? 'dot-up' : 'dot-down'}`} />
      <div className="was-item-info">
        <button className="was-item-name" onClick={() => onOpenWas(x.name)}>
          {x.name}
        </button>
        <div className="was-item-url">{x.url}</div>
      </div>
      <Sparkline points={trend} />
      <div className="was-item-meta">
        <span className={`status-badge ${x.wasUp ? 'up' : 'down'}`}>
          {x.wasUp ? '정상' : '중지'}
        </span>
        {x.httpCode > 0 && <span className="was-http">{x.httpCode}</span>}
        {x.error && <span className="was-error-tip" title={x.error}>⚠ 오류</span>}
        <span className="was-time">{timeStr}</span>
      </div>
      <div className="was-item-actions">
        <button className="btn btn-start btn-sm" onClick={() => onOpenWas(x.name, 'START')}>START</button>
        <button className="btn btn-stop  btn-sm" onClick={() => setConfirmAction('STOP')}>STOP</button>
        <button className="btn btn-kill  btn-sm" onClick={() => setConfirmAction('KILL')}>KILL</button>
        <button className="btn btn-log   btn-sm" onClick={() => onOpenWas(x.name, 'LOG')}>LOG</button>
      </div>

      {confirmAction && (
        <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) setConfirmAction(null) }}>
          <div className="confirm-box">
            <div className="confirm-title">
              {confirmAction === 'STOP' ? '⏹' : '💀'} {x.name}
            </div>
            <div className="confirm-msg">
              {confirmAction === 'STOP' ? 'STOP 하시겠습니까?' : 'KILL 하시겠습니까?'}
            </div>
            <div className="confirm-actions">
              <button
                className={`btn btn-sm ${confirmAction === 'STOP' ? 'btn-stop' : 'btn-kill'}`}
                onClick={() => { const a = confirmAction; setConfirmAction(null); onOpenWas(x.name, a) }}
              >
                네
              </button>
              <button className="btn btn-ghost btn-sm" onClick={() => setConfirmAction(null)}>아니요</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function ApachePort({ p }) {
  return (
    <div className={`apache-port ${p.up ? 'up' : 'down'}`} title={p.error || p.url}>
      <span className={`status-dot ${p.up ? 'dot-up' : 'dot-down'}`} />
      <span className="apache-port-no">:{p.port}</span>
      <span className={`status-badge ${p.up ? 'up' : 'down'}`}>{p.up ? '정상' : '장애'}</span>
      <span className="apache-port-meta">
        {p.httpCode > 0 ? p.httpCode : '—'} · {p.responseMs >= 0 ? `${p.responseMs}ms` : '—'}
      </span>
    </div>
  )
}

function ApacheItem({ x }) {
  const timeStr = x.checked ? x.checked.split('T')[1]?.slice(0, 8) : ''
  const errors = x.ports.filter(p => p.error)
  return (
    <div className="oom-item">
      <span className={`status-dot ${x.allUp ? 'dot-up' : 'dot-down'}`} style={{marginTop:3}} />
      <div className="oom-item-info">
        <div className="oom-item-name">{x.name}</div>
        <div className="oom-item-path">{x.host}</div>
        <div className="apache-ports">
          {x.ports.map(p => <ApachePort key={p.port} p={p} />)}
        </div>
        {errors.map(p => (
          <div key={p.port} style={{fontSize:11,color:'var(--danger)',marginTop:3}}>:{p.port} {p.error}</div>
        ))}
      </div>
      <div className="oom-item-right">
        {x.allUp
          ? <span className="status-badge up">정상</span>
          : <span className="status-badge down">⚠ 장애</span>
        }
        <div className="oom-time">{timeStr}</div>
      </div>
    </div>
  )
}

function TopSqlTable({ rows, updated, mode, error, onOpenSql }) {
  const rankCls = (i) => ['rank-1','rank-2','rank-3'][i] || null
  return (
    <>
      <div className="top-sql-meta">
        {updated
          ? (<>
              <span>🕐</span>
              <span>스냅샷: {updated}</span>
              <span style={{color:'var(--border)'}}>|</span>
              <span>mode: {mode || 'unknown'}</span>
            </>)
          : <span>로드 중…</span>
        }
        {error && <span style={{color:'var(--danger)',marginLeft:8}}>⚠ {error}</span>}
      </div>
      <div className="data-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>#</th><th>SQL_ID</th>
              <th style={{textAlign:'right'}}>실행수</th>
              <th style={{textAlign:'right'}}>총소요(s)</th>
              <th style={{textAlign:'right'}}>평균(s)</th>
              <th style={{textAlign:'right'}}>버퍼GET</th>
              <th style={{textAlign:'right'}}>디스크R</th>
              <th>최근활동</th><th>SQL 텍스트</th>
            </tr>
          </thead>
          <tbody>
            {(rows || []).length === 0 && (
              <tr><td colSpan={9}><div className="empty-state">데이터 없음</div></td></tr>
            )}
            {(rows || []).map((x, i) => (
              <tr key={x.sql_id || i}>
                <td>
                  {rankCls(i)
                    ? <span className={`rank-badge ${rankCls(i)}`}>{i+1}</span>
                    : <span style={{fontSize:11,color:'var(--fg-subtle)'}}>{i+1}</span>}
                </td>
                <td>
                  {x.sql_id
                    ? <button className="td-link" onClick={() => onOpenSql(x.sql_id)}>{x.sql_id}</button>
                    : '-'}
                </td>
                <td className="td-num">{(x.executions||0).toLocaleString()}</td>
                <td className="td-num" style={{color:x.total_elapsed_sec>10?'var(--danger)':undefined}}>
                  {x.total_elapsed_sec}
                </td>
                <td className="td-num" style={{color:x.avg_elapsed_sec>1?'var(--warning)':undefined}}>
                  {x.avg_elapsed_sec}
                </td>
                <td className="td-num">{(x.buffer_gets||0).toLocaleString()}</td>
                <td className="td-num">{(x.disk_reads||0).toLocaleString()}</td>
                <td className="td-mono">{x.last_active_time?.split('T')[1]?.slice(0,8)||x.last_active_time||''}</td>
                <td><div className="sql-text-preview">{x.sql_text||''}</div></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

// ─── 메인 대시보드 ──────────────────────────────────────────────────────────
export default function Dashboard({ onOpenSql, onOpenWas, onNotify }) {
  const [wasData, setWasData]   = useState({ list: [] })
  const [apacheData, setApacheData] = useState({ list: [] })
  const [topData, setTopData]   = useState({ rows: [], updated: null, mode: null, error: null })
  const [trendMap, setTrendMap] = useState({})
  const prevWasRef = useRef({})
  const prevApacheRef = useRef({})

  const [panels, setPanels]             = useState(loadPanels)
  const [showCustomize, setShowCustomize] = useState(false)
  const [showRestartAll, setShowRestartAll] = useState(false)

  const loadStatus = useCallback(async (force=false) => {
    try {
      const d = await jget('/api/status'+(force?'?force=1':''))
      setWasData(d)
      if (onNotify) {
        (d.list || []).forEach(item => {
          const prev = prevWasRef.current[item.name]
          if (prev === true && item.wasUp === false)
            onNotify('⚠ WAS 중지 감지', `${item.name} 서버가 중지되었습니다.`)
          prevWasRef.current[item.name] = item.wasUp
        })
      }
    } catch(e) { console.error(e) }
  }, [onNotify])

  const loadApache = useCallback(async (force=false) => {
    try {
      const d = await jget('/api/apache-health'+(force?'?force=1':''))
      setApacheData(d)
      if (onNotify) {
        (d.list || []).forEach(srv => {
          (srv.ports || []).forEach(p => {
            const key = `${srv.name}:${p.port}`
            const prev = prevApacheRef.current[key]
            if (prev === true && p.up === false)
              onNotify('🔴 Apache 장애 감지', `${srv.name} (${srv.host}) ${p.port} 포트 응답 없음`)
            prevApacheRef.current[key] = p.up
          })
        })
      }
    } catch(e) { console.error(e) }
  }, [onNotify])

  const loadTop = useCallback(async (force=false) => {
    try { setTopData(await jget('/api/top-sql'+(force?'?force=1':''))) }
    catch(e) { console.error(e) }
  }, [])

  const loadTrends = useCallback(async () => {
    try {
      const names = ['was1-1', 'was1-2', 'was2-1', 'was2-2']
      const results = await Promise.all(
        names.map(n => jget(`/api/response-trend?was=${n}&limit=20`).catch(() => ({ trend: [] })))
      )
      const map = {}
      names.forEach((n, i) => { map[n] = results[i].trend || [] })
      setTrendMap(map)
    } catch(e) { console.error(e) }
  }, [])

  useEffect(() => {
    loadStatus(); loadApache(); loadTop(); loadTrends()
    const t1 = setInterval(() => loadStatus(false), 30000)
    const t2 = setInterval(() => loadApache(false),  5000)
    const t3 = setInterval(() => loadTop(false),    60000)
    const t4 = setInterval(() => loadTrends(),      60000)
    return () => { clearInterval(t1); clearInterval(t2); clearInterval(t3); clearInterval(t4) }
  }, [loadStatus, loadApache, loadTop, loadTrends])

  function handlePanelChange(newPanels) {
    setPanels(newPanels)
    localStorage.setItem(STORAGE_KEY, JSON.stringify(newPanels))
  }

  // Render a single panel by ID
  function renderPanel(id) {
    switch (id) {
      case 'was':
        return (
          <div className="card" key="was">
            <div className="card-header">
              <div className="card-title"><div className="card-icon">🖥️</div> WAS 상태</div>
              <div className="card-header-actions">
                <span style={{fontSize:11,color:'var(--fg-subtle)'}}>이름 클릭 → 제어</span>
                <button className="btn btn-ghost btn-sm" onClick={() => loadStatus(true)}>↻ 즉시수집</button>
                <button className="btn btn-warn btn-sm" onClick={() => setShowRestartAll(true)}>🔄 전체 재기동</button>
              </div>
            </div>
            <div className="was-list">
              {wasData.list.map(x => <WasItem key={x.name} x={x} trend={trendMap[x.name]||[]} onOpenWas={onOpenWas} />)}
              {wasData.list.length === 0 && <div className="empty-state">수집 중…</div>}
            </div>
          </div>
        )
      case 'apache':
        return (
          <div className="card" key="apache">
            <div className="card-header">
              <div className="card-title"><div className="card-icon">🌐</div> Apache 헬스체크 (80 / 443)</div>
              <div className="card-header-actions">
                <span style={{fontSize:11,color:'var(--fg-subtle)'}}>{apacheData.interval || 5}초 주기</span>
                <button className="btn btn-ghost btn-sm" onClick={() => loadApache(true)}>↻ 즉시수집</button>
              </div>
            </div>
            <div className="oom-list">
              {apacheData.list.map(x => <ApacheItem key={x.name} x={x} />)}
              {apacheData.list.length === 0 && <div className="empty-state">수집 중…</div>}
            </div>
          </div>
        )
      case 'topsql':
        return (
          <div className="card" key="topsql">
            <div className="card-header">
              <div className="card-title"><div className="card-icon">🗄️</div> 최근 5분 Top SQL (상위 5)</div>
              <div style={{ display: 'flex', gap: 8 }}>
                <a className="btn btn-ghost btn-sm" href={`${API}/api/export/top-sql.csv`} download>⬇ CSV</a>
                <button className="btn btn-ghost btn-sm" onClick={() => loadTop(true)}>↻ 즉시수집</button>
              </div>
            </div>
            <TopSqlTable rows={topData.rows} updated={topData.updated} mode={topData.mode} error={topData.error} onOpenSql={onOpenSql} />
          </div>
        )
      case 'resource':     return <ResourcePanel       key="resource" />
      case 'process':      return <ProcessPanel        key="process" />
      case 'disk':         return <DiskPanel            key="disk" />
      case 'availability': return <AvailabilityPanel   key="availability" />
      case 'hotbackup':    return <HotBackupCheckPanel key="hotbackup" />
      case 'mariadb':      return <MariaDbPanel        key="mariadb" />
      default: return null
    }
  }

  // Render visible panels; if was+apache are adjacent, group them in cards-grid
  function renderPanels() {
    const visible = panels.filter(p => p.visible)
    const result = []
    let i = 0
    while (i < visible.length) {
      const cur  = visible[i]
      const next = visible[i + 1]
      const isWas = cur.id === 'was'
      const isApache = cur.id === 'apache'
      const nextIsApache = next?.id === 'apache'
      const nextIsWas = next?.id === 'was'

      if ((isWas && nextIsApache) || (isApache && nextIsWas)) {
        // Render side-by-side
        result.push(
          <div key="wasoom-grid" className="cards-grid">
            {renderPanel(cur.id)}
            {renderPanel(next.id)}
          </div>
        )
        i += 2
      } else {
        result.push(renderPanel(cur.id))
        i++
      }
    }
    return result
  }

  return (
    <>
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 8 }}>
        <button className="btn btn-ghost btn-sm" onClick={() => setShowCustomize(true)}>
          ⚙️ 패널 설정
        </button>
      </div>

      <SummaryStats wasList={wasData.list} apache={apacheData} />

      {renderPanels()}

      {showCustomize && (
        <CustomizeModal
          panels={panels}
          onChange={handlePanelChange}
          onClose={() => setShowCustomize(false)}
        />
      )}

      {showRestartAll && (
        <RestartAllModal
          wasNames={
            (wasData.list && wasData.list.length > 0)
              ? wasData.list.map(x => x.name)
              : ['was1-1', 'was1-2', 'was2-1', 'was2-2']
          }
          onClose={() => setShowRestartAll(false)}
          onDone={() => loadStatus(true)}
        />
      )}
    </>
  )
}
