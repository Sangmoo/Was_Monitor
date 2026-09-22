import { useState, useEffect, useRef, useCallback } from 'react'

const API = '/api'

/* ─── 다크모드 감지 ──────────────────────────────────────────── */
function useIsDark() {
  const [dark, setDark] = useState(
    () => document.documentElement.getAttribute('data-theme') === 'dark'
  )
  useEffect(() => {
    const obs = new MutationObserver(() =>
      setDark(document.documentElement.getAttribute('data-theme') === 'dark')
    )
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => obs.disconnect()
  }, [])
  return dark
}

/* ─── 색상 팔레트 (라이트 / 다크) ──────────────────────────── */
const TYPE_LIGHT = {
  TABLE:          { color: '#6366f1', bg: '#eef2ff', label: 'TABLE'       },
  PROCEDURE:      { color: '#0ea5e9', bg: '#e0f2fe', label: 'SP'          },
  FUNCTION:       { color: '#8b5cf6', bg: '#f5f3ff', label: 'FUNC'        },
  VIEW:           { color: '#10b981', bg: '#ecfdf5', label: 'VIEW'        },
  TRIGGER:        { color: '#f59e0b', bg: '#fffbeb', label: 'TRIGGER'     },
  PACKAGE:        { color: '#64748b', bg: '#f1f5f9', label: 'PKG'         },
  'PACKAGE BODY': { color: '#64748b', bg: '#f1f5f9', label: 'PKG BODY'   },
  XML:            { color: '#f97316', bg: '#fff7ed', label: 'XML'         },
  DAO:            { color: '#06b6d4', bg: '#ecfeff', label: 'DAO'         },
  SERVICE:        { color: '#22c55e', bg: '#f0fdf4', label: 'Service'     },
  CONTROLLER:     { color: '#ef4444', bg: '#fef2f2', label: 'Controller'  },
}
const TYPE_DARK = {
  TABLE:          { color: '#a5b4fc', bg: '#1e1b4b', label: 'TABLE'       },
  PROCEDURE:      { color: '#38bdf8', bg: '#0c2a3e', label: 'SP'          },
  FUNCTION:       { color: '#c4b5fd', bg: '#2e1065', label: 'FUNC'        },
  VIEW:           { color: '#34d399', bg: '#052e16', label: 'VIEW'        },
  TRIGGER:        { color: '#fbbf24', bg: '#1c0f00', label: 'TRIGGER'     },
  PACKAGE:        { color: '#94a3b8', bg: '#1e293b', label: 'PKG'         },
  'PACKAGE BODY': { color: '#94a3b8', bg: '#1e293b', label: 'PKG BODY'   },
  XML:            { color: '#fb923c', bg: '#2a1200', label: 'XML'         },
  DAO:            { color: '#22d3ee', bg: '#0a2a2e', label: 'DAO'         },
  SERVICE:        { color: '#4ade80', bg: '#052e16', label: 'Service'     },
  CONTROLLER:     { color: '#f87171', bg: '#2a0707', label: 'Controller'  },
}

function useMeta(type, dark) {
  const palette = dark ? TYPE_DARK : TYPE_LIGHT
  return palette[type?.toUpperCase()] || { color: dark ? '#94a3b8' : '#64748b', bg: dark ? '#1e293b' : '#f1f5f9', label: type || '?' }
}

function TypeBadge({ type }) {
  const dark = useIsDark()
  const meta = useMeta(type, dark)
  return (
    <span style={{
      display: 'inline-block', padding: '1px 7px', borderRadius: 99,
      fontSize: 11, fontWeight: 700, letterSpacing: 0.3,
      color: meta.color, background: meta.bg, border: `1px solid ${meta.color}44`,
    }}>{meta.label}</span>
  )
}

/* ─── 자동완성 ───────────────────────────────────────────────── */
function Autocomplete({ value, onChange, onSelect, suggestions }) {
  const [open, setOpen] = useState(false)
  const [idx, setIdx]   = useState(-1)
  const ref = useRef(null)

  const filtered = value.length >= 2
    ? suggestions.filter(s => s.name.includes(value.toUpperCase())).slice(0, 12)
    : []

  useEffect(() => { setOpen(filtered.length > 0); setIdx(-1) }, [filtered.length])
  useEffect(() => {
    const h = e => { if (!ref.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])

  const handleKey = e => {
    if (!open) return
    if (e.key === 'ArrowDown') { e.preventDefault(); setIdx(i => Math.min(i + 1, filtered.length - 1)) }
    if (e.key === 'ArrowUp')   { e.preventDefault(); setIdx(i => Math.max(i - 1, 0)) }
    if (e.key === 'Enter' && idx >= 0) { onSelect(filtered[idx].name); setOpen(false) }
    if (e.key === 'Escape') setOpen(false)
  }

  return (
    <div ref={ref} style={{ position: 'relative', flex: 1 }}>
      <input className="lin-search-input" type="text" value={value}
        placeholder="테이블명 입력 (예: T_APRV_INFO)"
        onChange={e => onChange(e.target.value)}
        onKeyDown={handleKey}
        onFocus={() => filtered.length && setOpen(true)}
        autoComplete="off" spellCheck={false}
      />
      {open && (
        <ul className="lin-autocomplete">
          {filtered.map((s, i) => (
            <li key={s.name} className={i === idx ? 'active' : ''}
              onMouseDown={() => { onSelect(s.name); setOpen(false) }}>
              <span style={{ fontSize: 11, color: 'var(--fg-muted)', marginRight: 6 }}>{s.schema}</span>
              {s.name}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ─── 복사 버튼 ──────────────────────────────────────────────── */
function CopyButton({ getText }) {
  const [copied, setCopied] = useState(false)
  const handleCopy = e => {
    e.stopPropagation()
    const text = getText()
    if (!text) return
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    })
  }
  return (
    <button className={`lin-copy-btn${copied ? ' copied' : ''}`} onClick={handleCopy}>
      {copied ? '✓ 복사됨' : '복사'}
    </button>
  )
}

/* ─── SQL 뷰어 모달 ──────────────────────────────────────────── */
function SqlModal({ stmt, onClose }) {
  if (!stmt) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box lin-src-modal" onClick={e => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <TypeBadge type={stmt.type} />
            <strong style={{ fontFamily: 'monospace' }}>{stmt.id}</strong>
            <span className={`lin-stmt-access ${stmt.access.toLowerCase()}`}>{stmt.access}</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <CopyButton getText={() => stmt.sql || ''} />
            <button className="modal-close" onClick={onClose}>✕</button>
          </div>
        </div>
        <div className="lin-src-body">
          <pre className="lin-src-pre">{stmt.sql || '(SQL 없음)'}</pre>
        </div>
      </div>
    </div>
  )
}

/* ─── Java 소스 모달 ─────────────────────────────────────────── */
function JavaModal({ node, onClose }) {
  const [src,     setSrc]     = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!node) return
    setLoading(true); setSrc(null)
    fetch(`${API}/lineage/java-source?path=${encodeURIComponent(node.path)}`)
      .then(r => r.json())
      .then(d => { setSrc(d.source || d.error); setLoading(false) })
      .catch(e => { setSrc(String(e)); setLoading(false) })
  }, [node?.path])

  if (!node) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box lin-src-modal lin-src-modal-lg" onClick={e => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <TypeBadge type={node.type} />
            <strong style={{ fontFamily: 'monospace' }}>{node.file}</strong>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            {!loading && src && <CopyButton getText={() => src} />}
            <button className="modal-close" onClick={onClose}>✕</button>
          </div>
        </div>
        <div className="lin-src-body">
          {loading
            ? <div className="lin-loading-center" style={{ padding: 40 }}><div className="lin-spinner" /></div>
            : <pre className="lin-src-pre">{src}</pre>}
        </div>
      </div>
    </div>
  )
}

/* ─── Oracle 소스 모달 ───────────────────────────────────────── */
function OracleModal({ obj, onClose }) {
  const [src,     setSrc]     = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!obj) return
    setLoading(true); setSrc(null)
    fetch(`${API}/lineage/object-detail?owner=${obj.schema}&name=${obj.name}&type=${obj.type}`)
      .then(r => r.json())
      .then(d => { setSrc(d.source || d.error); setLoading(false) })
      .catch(e => { setSrc(String(e)); setLoading(false) })
  }, [obj])

  if (!obj) return null
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box lin-src-modal lin-src-modal-lg" onClick={e => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <TypeBadge type={obj.type} />
            <strong style={{ fontFamily: 'monospace' }}>{obj.schema}.{obj.name}</strong>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            {!loading && src && <CopyButton getText={() => src} />}
            <button className="modal-close" onClick={onClose}>✕</button>
          </div>
        </div>
        <div className="lin-src-body">
          {loading
            ? <div className="lin-loading-center" style={{ padding: 40 }}><div className="lin-spinner" /></div>
            : <pre className="lin-src-pre">{src}</pre>}
        </div>
      </div>
    </div>
  )
}

/* ─── DB 객체 섹션 ──────────────────────────────────────────── */
function DbObjectsSection({ objects, onShowSource }) {
  if (!objects?.length) return (
    <div className="lin-empty-hint">Oracle에서 이 테이블을 직접 참조하는 SP/FUNC/VIEW 없음</div>
  )
  const grouped = objects.reduce((acc, obj) => {
    const t = obj.type || 'UNKNOWN'
    if (!acc[t]) acc[t] = []
    acc[t].push(obj)
    return acc
  }, {})
  return (
    <div className="lin-obj-grid">
      {Object.entries(grouped).map(([type, items]) => (
        <div key={type} className="lin-obj-group">
          <div className="lin-obj-group-header">
            <TypeBadge type={type} />
            <span className="lin-obj-count">{items.length}개</span>
          </div>
          <div className="lin-obj-list">
            {items.map(obj => (
              <div key={`${obj.schema}.${obj.name}`} className="lin-obj-item"
                onClick={() => onShowSource(obj)} title="클릭하여 소스 보기">
                <span className="lin-obj-schema">{obj.schema}</span>
                <span className="lin-obj-name">{obj.name}</span>
                <span className="lin-src-icon">📄</span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

/* ─── 프로그램 경로 섹션 ─────────────────────────────────────── */
function ProgramsSection({ programs, onShowSql, onShowJava }) {
  const [expanded, setExpanded] = useState({})
  const toggle = key => setExpanded(p => ({ ...p, [key]: !p[key] }))

  if (!programs?.length) return (
    <div className="lin-empty-hint">IND_ERP 소스에서 이 테이블을 참조하는 프로그램 없음</div>
  )
  if (programs[0]?.error) return (
    <div className="lin-error-hint">{programs[0].error}</div>
  )

  return (
    <div className="lin-prog-list">
      {programs.map((prog, i) => {
        const key = prog.xml_file || i
        const exp = expanded[key]
        const wCnt = prog.statements?.filter(s => s.access === 'WRITE').length || 0
        const rCnt = prog.statements?.filter(s => s.access === 'READ').length  || 0

        return (
          <div key={key} className="lin-prog-card">
            {/* 헤더 */}
            <div className="lin-prog-header" onClick={() => toggle(key)}>
              <span className="lin-prog-chevron">{exp ? '▾' : '▸'}</span>
              <div className="lin-prog-title">
                <span className="lin-prog-module">{prog.module}</span>
                <span className="lin-prog-xml">{prog.xml_file}</span>
              </div>
              <div className="lin-prog-badges">
                {rCnt > 0 && <span className="lin-badge read">READ ×{rCnt}</span>}
                {wCnt > 0 && <span className="lin-badge write">WRITE ×{wCnt}</span>}
              </div>
            </div>

            {/* 체인 흐름 */}
            <div className="lin-chain">
              <ChainNode type="XML"        info={{ file: prog.xml_file, path: null }} onShowJava={null} />
              <ChainArrow />
              <ChainNode type="DAO"        info={prog.dao}        onShowJava={info => onShowJava({ ...info, type: 'DAO' })} />
              <ChainArrow />
              <ChainNode type="SERVICE"    info={prog.service}    onShowJava={info => onShowJava({ ...info, type: 'SERVICE' })} />
              <ChainArrow />
              <ChainNode type="CONTROLLER" info={prog.controller} onShowJava={info => onShowJava({ ...info, type: 'CONTROLLER' })} />
            </div>

            {/* SQL 구문 목록 (펼침) */}
            {exp && (
              <div className="lin-stmts">
                <div className="lin-stmts-hint">SQL 구문을 클릭하면 내용을 확인할 수 있습니다</div>
                {prog.statements?.map((s, j) => (
                  <div key={j} className="lin-stmt clickable" onClick={() => onShowSql(s)}
                    title="클릭하여 SQL 보기">
                    <TypeBadge type={s.type} />
                    <span className="lin-stmt-id">{s.id}</span>
                    <span className={`lin-stmt-access ${s.access.toLowerCase()}`}>{s.access}</span>
                    <span className="lin-stmt-icon">🔍</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

function ChainNode({ type, info, onShowJava }) {
  const dark = useIsDark()
  const meta = useMeta(type, dark)
  const isAbsent = !info || !info.file
  const isClickable = !isAbsent && onShowJava && info.path

  return (
    <div
      className={`lin-chain-node${isAbsent ? ' absent' : ''}${isClickable ? ' clickable' : ''}`}
      style={isAbsent ? {} : { borderColor: meta.color }}
      onClick={isClickable ? () => onShowJava(info) : undefined}
      title={isClickable ? `${info.file} 소스 보기` : ''}
    >
      {isAbsent ? (
        <span style={{ color: 'var(--fg-subtle)', fontSize: 11 }}>—</span>
      ) : (
        <>
          <div className="lin-chain-node-type" style={{ background: meta.bg, color: meta.color }}>
            {meta.label}
            {isClickable && <span style={{ marginLeft: 3, fontSize: 9 }}>📄</span>}
          </div>
          <div className="lin-chain-node-label" title={info.file}>
            {(info.file || '').replace(/\.(java|xml)$/, '')}
          </div>
        </>
      )}
    </div>
  )
}

function ChainArrow() {
  return <div className="lin-chain-arrow">→</div>
}

/* ─── SVG 흐름도 ─────────────────────────────────────────────── */
function LineageGraph({ tableName, dbObjects, programs, onShowJava, onShowOracle }) {
  const dark = useIsDark()
  const palette = dark ? TYPE_DARK : TYPE_LIGHT

  const NODE_W = 155
  const NODE_H = 44
  const H_GAP  = 52
  const V_GAP  = 12

  // 노드 생성
  const tableNode  = { id: 'table', label: tableName, type: 'TABLE', layer: 0 }

  const dbNodes = (dbObjects || []).slice(0, 18).map((o, i) => ({
    id: `db_${i}`, label: o.name, type: o.type || 'PROCEDURE', layer: 1,
    meta: { schema: o.schema, name: o.name, type: o.type },
  }))

  const progNodes = []
  ;(programs || []).filter(p => !p.error).slice(0, 10).forEach((prog, i) => {
    if (prog.xml_file)           progNodes.push({ id: `xml_${i}`,  label: prog.xml_file,          type: 'XML',        layer: 2, group: i })
    if (prog.dao?.file)          progNodes.push({ id: `dao_${i}`,  label: prog.dao.file,           type: 'DAO',        layer: 3, group: i, java: prog.dao })
    if (prog.service?.file)      progNodes.push({ id: `svc_${i}`,  label: prog.service.file,       type: 'SERVICE',    layer: 4, group: i, java: prog.service })
    if (prog.controller?.file)   progNodes.push({ id: `ctrl_${i}`, label: prog.controller.file,    type: 'CONTROLLER', layer: 5, group: i, java: prog.controller })
  })

  const allNodes = [tableNode, ...dbNodes, ...progNodes]

  // 레이어별 Y 배치
  const byLayer = {}
  allNodes.forEach(n => {
    if (!byLayer[n.layer]) byLayer[n.layer] = []
    byLayer[n.layer].push(n)
  })

  const maxLayerCount = Math.max(...Object.values(byLayer).map(a => a.length), 1)
  const SVG_H = Math.max(320, maxLayerCount * (NODE_H + V_GAP) + 80)

  // X 좌표 (레이어별)
  const centerX = 30 + NODE_W + H_GAP
  const layerX = {
    0: centerX,
    1: 20,
    2: centerX + NODE_W + H_GAP,
    3: centerX + (NODE_W + H_GAP) * 2,
    4: centerX + (NODE_W + H_GAP) * 3,
    5: centerX + (NODE_W + H_GAP) * 4,
  }
  const SVG_W = (layerX[5] || layerX[4] || layerX[3] || layerX[2]) + NODE_W + 20

  Object.entries(byLayer).forEach(([lStr, nodes]) => {
    const l = parseInt(lStr)
    const total = nodes.length * (NODE_H + V_GAP) - V_GAP
    const startY = (SVG_H - total) / 2
    nodes.forEach((n, i) => {
      n.x = layerX[l] ?? 20
      n.y = startY + i * (NODE_H + V_GAP)
    })
  })

  // 엣지 생성
  const edges = []
  dbNodes.forEach(n => edges.push({ from: tableNode, to: n }))
  ;(programs || []).filter(p => !p.error).forEach((prog, i) => {
    const xml  = allNodes.find(n => n.id === `xml_${i}`)
    const dao  = allNodes.find(n => n.id === `dao_${i}`)
    const svc  = allNodes.find(n => n.id === `svc_${i}`)
    const ctrl = allNodes.find(n => n.id === `ctrl_${i}`)
    if (xml)           edges.push({ from: tableNode, to: xml })
    if (xml  && dao)   edges.push({ from: xml,  to: dao  })
    if (dao  && svc)   edges.push({ from: dao,  to: svc  })
    if (svc  && ctrl)  edges.push({ from: svc,  to: ctrl })
  })

  const cx = n => (n.x ?? 0) + NODE_W / 2
  const cy = n => (n.y ?? 0) + NODE_H / 2
  const fgText = dark ? '#e4e4e7' : '#1e293b'
  const fgMuted = dark ? '#71717a' : '#94a3b8'
  const edgeOpacity = dark ? 0.35 : 0.45

  return (
    <div style={{ overflowX: 'auto' }}>
      <svg width={SVG_W} height={SVG_H} style={{ fontFamily: 'inherit' }}>
        {/* 엣지 */}
        {edges.map((e, i) => {
          if (!e.from || !e.to) return null
          const x1 = cx(e.from), y1 = cy(e.from)
          const x2 = cx(e.to),   y2 = cy(e.to)
          const mx = (x1 + x2) / 2
          const col = (palette[e.to.type?.toUpperCase()] || palette.TABLE).color
          return (
            <path key={i}
              d={`M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`}
              fill="none" stroke={col} strokeWidth={1.5} strokeOpacity={edgeOpacity}
            />
          )
        })}
        {/* 노드 */}
        {allNodes.map(n => {
          const meta = palette[n.type?.toUpperCase()] || { color: fgMuted, bg: dark ? '#27272a' : '#f1f5f9', label: n.type }
          const x = n.x ?? 0, y = n.y ?? 0
          const short = (n.label || '').replace(/\.(java|xml)$/, '').slice(0, 22)
          const isClickable = (n.layer === 1 && n.meta) || (n.java)
          return (
            <g key={n.id}
              style={{ cursor: isClickable ? 'pointer' : 'default' }}
              onClick={() => {
                if (n.layer === 1 && n.meta) onShowOracle(n.meta)
                else if (n.java) onShowJava({ ...n.java, type: n.type })
              }}
            >
              <rect x={x} y={y} width={NODE_W} height={NODE_H} rx={7}
                fill={meta.bg} stroke={meta.color} strokeWidth={isClickable ? 1.8 : 1.2}
              />
              {isClickable && (
                <rect x={x + NODE_W - 18} y={y + 2} width={16} height={12} rx={3}
                  fill={meta.color} fillOpacity={0.15}
                />
              )}
              <text x={x + NODE_W / 2} y={y + 14} textAnchor="middle"
                fontSize={9} fontWeight={700} style={{ fill: meta.color }}>
                {meta.label}{isClickable ? ' 📄' : ''}
              </text>
              <text x={x + NODE_W / 2} y={y + 30} textAnchor="middle"
                fontSize={10} style={{ fill: n.type === 'TABLE' ? meta.color : fgText }}>
                {short}
              </text>
            </g>
          )
        })}
        {/* 레이어 레이블 */}
        {Object.entries({ 0: '테이블', 1: 'DB 객체', 2: 'XML', 3: 'DAO', 4: 'Service', 5: 'Controller' })
          .filter(([l]) => byLayer[l]?.length > 0)
          .map(([l, label]) => (
          <text key={l}
            x={(layerX[parseInt(l)] ?? 20) + NODE_W / 2}
            y={18} textAnchor="middle"
            fontSize={10} fontWeight={600}
            style={{ fill: fgMuted }}>
            {label}
          </text>
        ))}
      </svg>
    </div>
  )
}

/* ─── 메인 패널 ──────────────────────────────────────────────── */
export default function DataLineagePanel() {
  const [query,    setQuery]    = useState('')
  const [schema,   setSchema]   = useState('ALL')
  const [loading,  setLoading]  = useState(false)
  const [result,   setResult]   = useState(null)
  const [tables,   setTables]   = useState([])
  const [viewMode, setViewMode] = useState('list')
  // 모달 상태
  const [sqlModal,    setSqlModal]    = useState(null)   // stmt
  const [javaModal,   setJavaModal]   = useState(null)   // {file, path, type}
  const [oracleModal, setOracleModal] = useState(null)   // {schema, name, type}

  useEffect(() => {
    fetch(`${API}/lineage/tables`)
      .then(r => r.json())
      .then(d => Array.isArray(d) && setTables(d))
      .catch(() => {})
  }, [])

  const doSearch = useCallback((tbl = query) => {
    const q = tbl.trim().toUpperCase()
    if (!q) return
    setLoading(true); setResult(null)
    fetch(`${API}/lineage/search?table=${encodeURIComponent(q)}&schema=${schema}`)
      .then(r => r.json())
      .then(d => { setResult(d); setLoading(false) })
      .catch(e => { setResult({ error: String(e) }); setLoading(false) })
  }, [query, schema])

  const handleSelect = name => { setQuery(name); doSearch(name) }

  const totalDbObjs = result?.db_objects?.length || 0
  const totalProgs  = result?.programs?.filter(p => !p.error)?.length || 0

  return (
    <div className="lin-panel">
      <style>{STYLES}</style>

      {/* ─── 검색 바 ─── */}
      <div className="lin-search-bar">
        <Autocomplete value={query} onChange={setQuery} onSelect={handleSelect} suggestions={tables} />
        <select className="lin-schema-select" value={schema} onChange={e => setSchema(e.target.value)}>
          <option value="ALL">모든 스키마</option>
          <option value="SS10">SS10</option>
          <option value="SS10DEV">SS10DEV</option>
        </select>
        <button className="lin-search-btn" onClick={() => doSearch()} disabled={loading || !query.trim()}>
          {loading ? '검색 중…' : '🔍 검색'}
        </button>
      </div>

      {/* ─── 환영 ─── */}
      {!result && !loading && (
        <div className="lin-welcome">
          <div className="lin-welcome-icon">🗺️</div>
          <div className="lin-welcome-title">전사 인터페이스 데이터 맵</div>
          <div className="lin-welcome-desc">
            테이블명을 입력하면 해당 테이블을 참조하는<br/>
            <strong>Oracle SP/FUNC/VIEW</strong> 와 <strong>ERP 프로그램 경로</strong>를<br/>
            한눈에 확인할 수 있습니다.
          </div>
          <div className="lin-welcome-examples">
            {['T_APRV_INFO', 'T_BIZ_COMP', 'T_PRE_REAL_SAMT'].map(t => (
              <button key={t} className="lin-example-btn" onClick={() => handleSelect(t)}>{t}</button>
            ))}
          </div>
        </div>
      )}

      {/* ─── 로딩 ─── */}
      {loading && (
        <div className="lin-loading-center">
          <div className="lin-spinner" />
          <div>Oracle 쿼리 + ERP 소스 스캔 중…</div>
        </div>
      )}

      {/* ─── 결과 ─── */}
      {result && !loading && (
        <>
          <div className="lin-result-header">
            <div className="lin-result-title">
              <TypeBadge type="TABLE" />
              <strong style={{ fontSize: 16, fontFamily: 'monospace' }}>{result.table}</strong>
            </div>
            <div className="lin-result-stats">
              <span className="lin-stat-badge db">DB 객체 {totalDbObjs}개</span>
              <span className="lin-stat-badge prog">프로그램 {totalProgs}개</span>
            </div>
            <div className="lin-view-toggle">
              <button className={`lin-toggle-btn${viewMode === 'list' ? ' active' : ''}`} onClick={() => setViewMode('list')}>목록</button>
              <button className={`lin-toggle-btn${viewMode === 'graph' ? ' active' : ''}`} onClick={() => setViewMode('graph')}>흐름도</button>
            </div>
          </div>

          {result.error && <div className="lin-warn">⚠ {result.error}</div>}

          {viewMode === 'list' ? (
            <div className="lin-list-view">
              <div className="lin-section">
                <div className="lin-section-title">
                  <span>🗄 Oracle DB 객체</span>
                  <span className="lin-section-sub">클릭하면 소스코드를 확인할 수 있습니다</span>
                </div>
                <DbObjectsSection objects={result.db_objects} onShowSource={setOracleModal} />
              </div>
              <div className="lin-section">
                <div className="lin-section-title">
                  <span>☕ ERP 프로그램 경로</span>
                  <span className="lin-section-sub">체인 노드 또는 SQL 구문 클릭 시 소스 확인</span>
                </div>
                <ProgramsSection
                  programs={result.programs}
                  onShowSql={setSqlModal}
                  onShowJava={setJavaModal}
                />
              </div>
            </div>
          ) : (
            <div className="lin-graph-view">
              <LineageGraph
                tableName={result.table}
                dbObjects={result.db_objects}
                programs={result.programs}
                onShowJava={setJavaModal}
                onShowOracle={setOracleModal}
              />
            </div>
          )}
        </>
      )}

      {/* ─── 모달들 ─── */}
      {sqlModal    && <SqlModal    stmt={sqlModal}    onClose={() => setSqlModal(null)} />}
      {javaModal   && <JavaModal   node={javaModal}   onClose={() => setJavaModal(null)} />}
      {oracleModal && <OracleModal obj={oracleModal}  onClose={() => setOracleModal(null)} />}
    </div>
  )
}

/* ─── CSS ────────────────────────────────────────────────────── */
const STYLES = `
.lin-panel {
  padding: 24px;
  max-width: 1400px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
/* 검색 바 */
.lin-search-bar { display: flex; gap: 10px; align-items: center; }
.lin-search-input {
  width: 100%; padding: 10px 14px; font-size: 14px;
  border: 1.5px solid var(--border); border-radius: var(--radius);
  background: var(--surface); color: var(--fg);
  outline: none; transition: border-color .15s;
}
.lin-search-input:focus { border-color: var(--accent); }
.lin-schema-select {
  padding: 10px 12px; font-size: 13px;
  border: 1.5px solid var(--border); border-radius: var(--radius);
  background: var(--surface); color: var(--fg);
  cursor: pointer; white-space: nowrap;
}
.lin-search-btn {
  padding: 10px 20px; font-size: 13px; font-weight: 600;
  border: none; border-radius: var(--radius);
  background: var(--accent); color: #fff;
  cursor: pointer; white-space: nowrap; transition: background .15s;
}
.lin-search-btn:hover:not(:disabled) { background: var(--accent-hover); }
.lin-search-btn:disabled { opacity: .5; cursor: not-allowed; }
/* 자동완성 */
.lin-autocomplete {
  position: absolute; top: calc(100% + 4px); left: 0; right: 0;
  background: var(--surface); border: 1.5px solid var(--border);
  border-radius: var(--radius); box-shadow: var(--shadow);
  max-height: 260px; overflow-y: auto; z-index: 100;
  list-style: none; margin: 0; padding: 4px 0;
}
.lin-autocomplete li {
  padding: 8px 14px; font-size: 13px; cursor: pointer;
  color: var(--fg); font-family: monospace;
}
.lin-autocomplete li:hover, .lin-autocomplete li.active {
  background: var(--accent-light); color: var(--accent);
}
/* 환영 */
.lin-welcome {
  display: flex; flex-direction: column; align-items: center;
  gap: 14px; padding: 60px 20px; color: var(--fg-muted); text-align: center;
}
.lin-welcome-icon  { font-size: 52px; }
.lin-welcome-title { font-size: 20px; font-weight: 700; color: var(--fg); }
.lin-welcome-desc  { font-size: 14px; line-height: 1.7; }
.lin-welcome-examples {
  display: flex; gap: 10px; flex-wrap: wrap; justify-content: center; margin-top: 8px;
}
.lin-example-btn {
  padding: 6px 14px; font-size: 12px; font-family: monospace;
  border: 1.5px solid var(--accent); border-radius: 99px;
  background: var(--accent-light); color: var(--accent);
  cursor: pointer; font-weight: 600; transition: background .15s, color .15s;
}
.lin-example-btn:hover { background: var(--accent); color: #fff; }
/* 로딩 */
.lin-loading-center {
  display: flex; flex-direction: column; align-items: center;
  gap: 14px; padding: 60px; color: var(--fg-muted); font-size: 14px;
}
.lin-spinner {
  width: 36px; height: 36px;
  border: 3px solid var(--border); border-top-color: var(--accent);
  border-radius: 50%; animation: linSpin .7s linear infinite;
}
@keyframes linSpin { to { transform: rotate(360deg); } }
/* 결과 헤더 */
.lin-result-header {
  display: flex; align-items: center; gap: 14px; flex-wrap: wrap;
}
.lin-result-title  { display: flex; align-items: center; gap: 8px; flex: 1; }
.lin-result-stats  { display: flex; gap: 8px; }
.lin-stat-badge    { padding: 3px 10px; border-radius: 99px; font-size: 12px; font-weight: 600; }
.lin-stat-badge.db   { background: var(--info-bg);    color: var(--info);    }
.lin-stat-badge.prog { background: var(--success-bg); color: var(--success); }
.lin-view-toggle {
  display: flex; border: 1.5px solid var(--border);
  border-radius: var(--radius-sm); overflow: hidden;
}
.lin-toggle-btn {
  padding: 6px 14px; font-size: 12px; font-weight: 600;
  border: none; background: transparent; color: var(--fg-muted);
  cursor: pointer; transition: background .15s, color .15s;
}
.lin-toggle-btn.active { background: var(--accent); color: #fff; }
.lin-toggle-btn:hover:not(.active) { background: var(--surface-raised); }
.lin-warn {
  padding: 10px 14px; background: var(--warning-bg);
  border: 1px solid var(--warning-border); border-radius: var(--radius-sm);
  font-size: 13px; color: var(--warning);
}
/* 목록 뷰 */
.lin-list-view { display: flex; flex-direction: column; gap: 20px; }
.lin-section {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius-lg); overflow: hidden;
}
.lin-section-title {
  display: flex; align-items: center; gap: 10px;
  padding: 14px 18px; font-size: 14px; font-weight: 700;
  border-bottom: 1px solid var(--border); background: var(--surface-raised);
}
.lin-section-sub { font-size: 12px; font-weight: 400; color: var(--fg-muted); }
.lin-empty-hint { padding: 24px 18px; color: var(--fg-subtle); font-size: 13px; }
.lin-error-hint { padding: 14px 18px; color: var(--danger); font-size: 13px; }
/* DB 객체 */
.lin-obj-grid { display: flex; flex-wrap: wrap; gap: 0; }
.lin-obj-group {
  flex: 1; min-width: 200px;
  border-right: 1px solid var(--border);
}
.lin-obj-group:last-child { border-right: none; }
.lin-obj-group-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 10px 14px 6px; font-size: 12px;
}
.lin-obj-count { color: var(--fg-muted); font-size: 11px; }
.lin-obj-list  { padding: 0 8px 10px; }
.lin-obj-item {
  display: flex; align-items: center; gap: 6px;
  padding: 5px 6px; border-radius: var(--radius-sm);
  font-size: 12px; cursor: pointer; transition: background .1s;
}
.lin-obj-item:hover { background: var(--accent-light); }
.lin-obj-schema {
  font-size: 10px; color: var(--fg-muted);
  background: var(--surface-raised); padding: 1px 5px; border-radius: 4px;
}
.lin-obj-name {
  flex: 1; font-family: monospace; font-size: 12px; color: var(--fg);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.lin-src-icon { font-size: 11px; color: var(--fg-muted); }
/* 프로그램 카드 */
.lin-prog-list   { display: flex; flex-direction: column; }
.lin-prog-card   { border-bottom: 1px solid var(--border); }
.lin-prog-card:last-child { border-bottom: none; }
.lin-prog-header {
  display: flex; align-items: center; gap: 10px; padding: 12px 18px;
  cursor: pointer; transition: background .1s;
}
.lin-prog-header:hover { background: var(--surface-raised); }
.lin-prog-chevron { font-size: 10px; color: var(--fg-muted); width: 12px; }
.lin-prog-title  { flex: 1; display: flex; flex-direction: column; gap: 2px; }
.lin-prog-module { font-size: 13px; font-weight: 700; font-family: monospace; color: var(--fg); }
.lin-prog-xml    { font-size: 11px; color: var(--fg-muted); }
.lin-prog-badges { display: flex; gap: 6px; }
.lin-badge { padding: 2px 8px; border-radius: 99px; font-size: 11px; font-weight: 700; }
.lin-badge.read  { background: var(--info-bg);    color: var(--info);    }
.lin-badge.write { background: var(--warning-bg); color: var(--warning); }
/* 체인 */
.lin-chain {
  display: flex; align-items: center; gap: 0;
  padding: 8px 18px 14px 40px; overflow-x: auto;
}
.lin-chain-node {
  min-width: 130px; max-width: 160px;
  border: 1.5px solid var(--border);
  border-radius: var(--radius-sm); overflow: hidden; flex-shrink: 0;
}
.lin-chain-node.clickable { cursor: pointer; transition: box-shadow .15s; }
.lin-chain-node.clickable:hover { box-shadow: 0 0 0 2px var(--accent); }
.lin-chain-node.absent {
  display: flex; align-items: center; justify-content: center;
  min-height: 44px; border-style: dashed;
}
.lin-chain-node-type {
  padding: 2px 8px; font-size: 10px; font-weight: 700; text-align: center;
}
.lin-chain-node-label {
  padding: 4px 8px; font-size: 11px; font-family: monospace;
  color: var(--fg); overflow: hidden; text-overflow: ellipsis;
  white-space: nowrap; text-align: center;
}
.lin-chain-arrow { color: var(--fg-muted); font-size: 16px; padding: 0 5px; flex-shrink: 0; }
/* SQL 구문 */
.lin-stmts { display: flex; flex-direction: column; gap: 4px; padding: 4px 18px 14px 40px; }
.lin-stmts-hint { font-size: 11px; color: var(--fg-subtle); margin-bottom: 4px; }
.lin-stmt {
  display: flex; align-items: center; gap: 8px;
  padding: 6px 10px; border-radius: var(--radius-sm); background: var(--surface-raised);
  font-size: 12px;
}
.lin-stmt.clickable { cursor: pointer; transition: background .1s; }
.lin-stmt.clickable:hover { background: var(--accent-light); }
.lin-stmt-id {
  flex: 1; font-family: monospace; color: var(--fg);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.lin-stmt-access { font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 99px; }
.lin-stmt-access.read  { background: var(--info-bg);    color: var(--info);    }
.lin-stmt-access.write { background: var(--warning-bg); color: var(--warning); }
.lin-stmt-icon { font-size: 11px; color: var(--fg-muted); }
/* 그래프 뷰 */
.lin-graph-view {
  background: var(--surface); border: 1px solid var(--border);
  border-radius: var(--radius-lg); padding: 20px;
}
/* 소스 모달 */
.lin-src-modal {
  width: 680px; max-width: 95vw; max-height: 75vh;
  display: flex; flex-direction: column;
}
.lin-src-modal-lg { width: 860px; max-height: 80vh; }
.lin-src-body { flex: 1; overflow: auto; padding: 16px; }
.lin-src-pre {
  margin: 0; font-size: 12px; line-height: 1.65;
  color: var(--console-fg); background: var(--console-bg);
  padding: 16px; border-radius: var(--radius-sm);
  white-space: pre; word-break: normal; tab-size: 4;
}
.lin-loading { padding: 20px; color: var(--fg-muted); text-align: center; }
/* 복사 버튼 */
.lin-copy-btn {
  padding: 4px 12px; font-size: 12px; font-weight: 600;
  border: 1.5px solid var(--border); border-radius: var(--radius-sm);
  background: var(--surface-raised); color: var(--fg-muted);
  cursor: pointer; transition: background .15s, color .15s, border-color .15s;
  white-space: nowrap;
}
.lin-copy-btn:hover { background: var(--accent-light); color: var(--accent); border-color: var(--accent); }
.lin-copy-btn.copied { background: var(--success-bg); color: var(--success); border-color: var(--success); }
`
