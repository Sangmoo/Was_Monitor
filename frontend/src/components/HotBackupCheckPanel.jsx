import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

function buildTree(entries, basePath) {
  const normalize = (p) => p.replace(/\/$/, '')
  const base = normalize(basePath)
  const root = { name: base.split('/').pop(), path: base, children: {}, isDir: true, mtime_str: '' }
  entries.forEach(({ path: line, mtime_str }) => {
    line = normalize(line)
    if (line === base) { root.mtime_str = mtime_str; return }
    if (!line.startsWith(base + '/')) return
    const rel   = line.slice(base.length + 1)
    const parts = rel.split('/')
    let   node  = root
    let   cur   = base
    for (const part of parts) {
      cur += '/' + part
      if (!node.children[part]) {
        node.children[part] = { name: part, path: cur, children: {}, isDir: false, mtime_str: '' }
      }
      node = node.children[part]
    }
    node.mtime_str = mtime_str
  })
  const markDirs = (n) => {
    if (Object.keys(n.children).length > 0) { n.isDir = true; Object.values(n.children).forEach(markDirs) }
  }
  markDirs(root)
  return root
}

function TreeNode({ node, depth = 0 }) {
  const [open, setOpen] = useState(depth < 2)
  const hasChildren = Object.keys(node.children).length > 0
  const icon = node.isDir ? (open ? '📂' : '📁') : '📄'
  return (
    <div className="hb-tree-node">
      <div className={`hb-tree-row${hasChildren ? ' hb-tree-dir' : ''}`}
        style={{ paddingLeft: depth * 16 + 4 }}
        onClick={() => hasChildren && setOpen(v => !v)}
      >
        <span className="hb-tree-icon">{icon}</span>
        <span className="hb-tree-name">{node.name}</span>
        {hasChildren && <span className="hb-tree-count">{Object.keys(node.children).length}개</span>}
        {node.mtime_str && <span className="hb-tree-mtime">{node.mtime_str}</span>}
      </div>
      {open && hasChildren && (
        <div>
          {Object.values(node.children)
            .sort((a, b) => { if (a.isDir !== b.isDir) return a.isDir ? -1 : 1; return a.name.localeCompare(b.name) })
            .map(child => <TreeNode key={child.path} node={child} depth={depth + 1} />)}
        </div>
      )}
    </div>
  )
}

function TreeModal({ serverKey, folder, basePath, onClose }) {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    if (!folder) return
    setLoading(true)
    fetch(`${API}/api/hotbackup-check/tree?server=${encodeURIComponent(serverKey)}&folder=${encodeURIComponent(folder)}`, { cache: 'no-store' })
      .then(r => r.json()).then(j => { setData(j); setLoading(false) })
      .catch(e => { setData({ error: String(e) }); setLoading(false) })
  }, [serverKey, folder])
  useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [onClose])
  const tree = (data && !data.error && data.entries) ? buildTree(data.entries, data.base_path) : null
  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal-box" style={{ maxWidth: 660 }}>
        <div className="modal-header">
          <div className="modal-title">
            <span>📁</span>
            <span style={{ fontFamily: 'ui-monospace,monospace', fontSize: 14 }}>{folder}</span>
            {data?.duration_str && <span className="hb-duration-badge">{data.duration_str}</span>}
          </div>
          <button className="modal-close" onClick={onClose}>✕ 닫기</button>
        </div>
        <div className="modal-scroll">
          <div className="modal-body" style={{ padding: '12px 16px' }}>
            {loading ? (
              <div className="empty-state"><div className="spinner" style={{ margin: '0 auto 10px' }} /><div>트리 로드 중…</div></div>
            ) : data?.error ? (
              <div style={{ color: 'var(--danger)', padding: 16, background: 'var(--danger-bg)', borderRadius: 'var(--radius)', border: '1px solid var(--danger-border)' }}>⚠ {data.error}</div>
            ) : tree ? (
              <>
                <div style={{ fontSize: 11, color: 'var(--fg-subtle)', marginBottom: 10 }}>
                  경로: {data.base_path} · {data.entries?.length}개 항목 (최대 1,000)
                  {data.min_mtime_str && data.max_mtime_str && <span style={{ marginLeft: 8 }}>· {data.min_mtime_str} → {data.max_mtime_str}</span>}
                </div>
                <div className="hb-tree-wrap">
                  {Object.values(tree.children)
                    .sort((a, b) => { if (a.isDir !== b.isDir) return a.isDir ? -1 : 1; return a.name.localeCompare(b.name) })
                    .map(child => <TreeNode key={child.path} node={child} depth={0} />)}
                </div>
              </>
            ) : <div className="empty-state">항목 없음</div>}
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── 요약 카드 (모든 서버 한눈에) ─────────────────────────────────────────
function SummaryView({ onSelectServer }) {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(() => {
    setLoading(true)
    fetch(`${API}/api/hotbackup-check/summary`, { cache: 'no-store' })
      .then(r => r.json()).then(j => { setData(j); setLoading(false) })
      .catch(e => { setData({ error: String(e) }); setLoading(false) })
  }, [])

  useEffect(() => { load(); const t = setInterval(load, 300000); return () => clearInterval(t) }, [load])

  if (loading && !data) return <div className="empty-state"><div className="spinner" style={{ margin: '0 auto 8px' }} />수집 중…</div>
  if (data?.error) return <div style={{ padding: '12px 18px', color: 'var(--danger)', fontSize: 13 }}>⚠ {data.error}</div>

  const servers = data?.servers || []
  return (
    <div className="hb-summary-grid">
      {servers.map(s => (
        <div key={s.key} className={`hb-summary-card${s.status === 'error' ? ' hb-summary-error' : ''}`}
          onClick={() => onSelectServer(s.key)}
          title="클릭 → 상세 보기"
        >
          <div className="hb-summary-label">
            <span className="hb-summary-icon">💾</span>
            <span className="hb-summary-name">{s.label}</span>
            {s.status === 'error' && <span style={{ color: 'var(--danger)', fontSize: 11, marginLeft: 4 }}>⚠</span>}
          </div>
          <div className="hb-summary-host">{s.host}</div>
          <div className="hb-summary-stats">
            <span className="hb-summary-gb">{s.total_gb}</span>
            <span className="hb-summary-cnt">{s.folder_count}개 폴더</span>
          </div>
          {s.latest && s.latest !== '-' && (
            <div className="hb-summary-latest">최신: {s.latest}</div>
          )}
          {s.status === 'error' && s.error && (
            <div className="hb-summary-err-msg">{s.error.substring(0, 60)}</div>
          )}
        </div>
      ))}
    </div>
  )
}

// ─── 상세 뷰 (기존 단일 서버 보기) ────────────────────────────────────────
function DetailView({ initialServer, servers }) {
  const [serverKey, setServerKey] = useState(initialServer || (servers[0]?.key ?? ''))
  const [data, setData]           = useState(null)
  const [loading, setLoading]     = useState(false)
  const [treeFolder, setTreeFolder] = useState(null)

  const load = useCallback(async (key) => {
    if (!key) return
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/hotbackup-check?server=${encodeURIComponent(key)}`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) { setData({ error: String(e) }) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => {
    if (!serverKey) return
    setData(null); setTreeFolder(null)
    load(serverKey)
    const t = setInterval(() => load(serverKey), 300000)
    return () => clearInterval(t)
  }, [serverKey, load])

  // initialServer prop 변경 시 (요약 카드 클릭)
  useEffect(() => {
    if (initialServer && initialServer !== serverKey) setServerKey(initialServer)
  }, [initialServer]) // eslint-disable-line

  const d = data || {}
  const folders = d.folders || []
  const currentServer = servers.find(s => s.key === serverKey)

  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 18px 0' }}>
        {currentServer?.host && (
          <span style={{ fontSize: 11, color: 'var(--fg-muted)', fontFamily: 'ui-monospace,monospace', flex: 1 }}>
            {currentServer.host} · {currentServer.base}
          </span>
        )}
        {d.total_gb && d.total_gb !== '-' && <span className="hb-total-badge">전체 {d.total_gb}</span>}
        {servers.length > 1 && (
          <select className="form-select" value={serverKey} onChange={e => setServerKey(e.target.value)} style={{ minWidth: 80 }}>
            {servers.map(s => <option key={s.key} value={s.key}>{s.label}</option>)}
          </select>
        )}
        <button className="btn btn-ghost btn-sm" onClick={() => load(serverKey)} disabled={loading}>
          {loading ? '…' : '↻ 새로고침'}
        </button>
      </div>

      {d.error ? (
        <div style={{ padding: '12px 18px', color: 'var(--danger)', fontSize: 13 }}>⚠ {d.error}</div>
      ) : !data ? (
        <div className="empty-state">수집 중…</div>
      ) : folders.length === 0 ? (
        <div className="empty-state">백업 폴더 없음</div>
      ) : (
        <div className="hb-folder-list">
          {folders.map((f) => (
            <div key={f.name} className="hb-folder-item" onDoubleClick={() => setTreeFolder(f.name)} title="더블클릭 → 내부 파일 트리">
              <span className="hb-folder-icon">📁</span>
              <span className="hb-folder-name">{f.name}</span>
              <span className="hb-folder-size">{f.size_gb} GB</span>
              {f.mtime_str && <span className="hb-folder-mtime">{f.mtime_str}</span>}
              <span className="hb-folder-hint">더블클릭</span>
            </div>
          ))}
        </div>
      )}
      {d.checked && <div style={{ padding: '4px 18px 8px', fontSize: 11, color: 'var(--fg-subtle)' }}>수집: {d.checked}</div>}

      {treeFolder && (
        <TreeModal serverKey={serverKey} folder={treeFolder} basePath={`${d.base}/${treeFolder}`} onClose={() => setTreeFolder(null)} />
      )}
    </>
  )
}

// ─── 메인 패널 ─────────────────────────────────────────────────────────────
export default function HotBackupCheckPanel() {
  const [servers, setServers]   = useState([])
  const [view, setView]         = useState('summary')   // 'summary' | 'detail'
  const [targetServer, setTargetServer] = useState(null)

  useEffect(() => {
    fetch(`${API}/api/hotbackup-check/servers`, { cache: 'no-store' })
      .then(r => r.json()).then(list => { setServers(list) })
      .catch(() => {})
  }, [])

  const handleSummaryClick = (key) => {
    setTargetServer(key)
    setView('detail')
  }

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <div className="card-icon">💾</div> HotBackup Check
        </div>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <button
            className={`btn btn-sm${view === 'summary' ? ' btn-primary' : ' btn-ghost'}`}
            onClick={() => setView('summary')}
          >📊 요약</button>
          <button
            className={`btn btn-sm${view === 'detail' ? ' btn-primary' : ' btn-ghost'}`}
            onClick={() => setView('detail')}
          >📁 상세</button>
        </div>
      </div>

      {view === 'summary' ? (
        <SummaryView onSelectServer={handleSummaryClick} />
      ) : (
        <DetailView initialServer={targetServer} servers={servers} />
      )}
    </div>
  )
}
