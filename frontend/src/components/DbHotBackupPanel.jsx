import { useState, useEffect, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

// entries [{path, mtime_str}] → 중첩 트리 구조로 변환
function buildTree(entries, basePath) {
  const normalize = (p) => p.replace(/\/$/, '')
  const base = normalize(basePath)
  const root = { name: base.split('/').pop(), path: base, children: {}, isDir: true, mtime_str: '' }

  entries.forEach(({ path: line, mtime_str }) => {
    line = normalize(line)
    if (line === base) {
      root.mtime_str = mtime_str
      return
    }
    if (!line.startsWith(base + '/')) return
    const rel   = line.slice(base.length + 1)   // e.g. "arch/file.arc"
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

  // 자식이 있으면 디렉토리
  const markDirs = (n) => {
    if (Object.keys(n.children).length > 0) {
      n.isDir = true
      Object.values(n.children).forEach(markDirs)
    }
  }
  markDirs(root)
  return root
}

// 트리 노드 재귀 렌더링
function TreeNode({ node, depth = 0 }) {
  const [open, setOpen] = useState(depth < 2)
  const hasChildren = Object.keys(node.children).length > 0
  const icon = node.isDir ? (open ? '📂' : '📁') : '📄'

  return (
    <div className="hb-tree-node">
      <div
        className={`hb-tree-row${hasChildren ? ' hb-tree-dir' : ''}`}
        style={{ paddingLeft: depth * 16 + 4 }}
        onClick={() => hasChildren && setOpen(v => !v)}
      >
        <span className="hb-tree-icon">{icon}</span>
        <span className="hb-tree-name">{node.name}</span>
        {hasChildren && (
          <span className="hb-tree-count">{Object.keys(node.children).length}개</span>
        )}
        {node.mtime_str && (
          <span className="hb-tree-mtime">{node.mtime_str}</span>
        )}
      </div>
      {open && hasChildren && (
        <div>
          {Object.values(node.children)
            .sort((a, b) => {
              if (a.isDir !== b.isDir) return a.isDir ? -1 : 1
              return a.name.localeCompare(b.name)
            })
            .map(child => (
              <TreeNode key={child.path} node={child} depth={depth + 1} />
            ))
          }
        </div>
      )}
    </div>
  )
}

// 트리 모달
function TreeModal({ folder, basePath, onClose }) {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!folder) return
    setLoading(true)
    fetch(`${API}/api/db-hotbackup/tree?folder=${encodeURIComponent(folder)}`, { cache: 'no-store' })
      .then(r => r.json())
      .then(j => { setData(j); setLoading(false) })
      .catch(e => { setData({ error: String(e) }); setLoading(false) })
  }, [folder])

  useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  const tree = (data && !data.error && data.entries)
    ? buildTree(data.entries, data.base_path)
    : null

  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal-box" style={{ maxWidth: 660 }}>
        <div className="modal-header">
          <div className="modal-title">
            <span>📁</span>
            <span style={{ fontFamily: 'ui-monospace,monospace', fontSize: 14 }}>{folder}</span>
            {data?.duration_str && (
              <span className="hb-duration-badge">{data.duration_str}</span>
            )}
          </div>
          <button className="modal-close" onClick={onClose}>✕ 닫기</button>
        </div>
        <div className="modal-scroll">
          <div className="modal-body" style={{ padding: '12px 16px' }}>
            {loading ? (
              <div className="empty-state">
                <div className="spinner" style={{ margin: '0 auto 10px' }} />
                <div>트리 로드 중…</div>
              </div>
            ) : data?.error ? (
              <div style={{ color: 'var(--danger)', padding: 16, background: 'var(--danger-bg)', borderRadius: 'var(--radius)', border: '1px solid var(--danger-border)' }}>
                ⚠ {data.error}
              </div>
            ) : tree ? (
              <>
                <div style={{ fontSize: 11, color: 'var(--fg-subtle)', marginBottom: 10 }}>
                  경로: {data.base_path} · {data.entries?.length}개 항목 (최대 1,000)
                  {data.min_mtime_str && data.max_mtime_str && (
                    <span style={{ marginLeft: 8 }}>
                      · {data.min_mtime_str} → {data.max_mtime_str}
                    </span>
                  )}
                </div>
                <div className="hb-tree-wrap">
                  {Object.values(tree.children)
                    .sort((a, b) => {
                      if (a.isDir !== b.isDir) return a.isDir ? -1 : 1
                      return a.name.localeCompare(b.name)
                    })
                    .map(child => <TreeNode key={child.path} node={child} depth={0} />)
                  }
                </div>
              </>
            ) : (
              <div className="empty-state">항목 없음</div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export default function DbHotBackupPanel() {
  const [data, setData]         = useState(null)
  const [loading, setLoading]   = useState(false)
  const [treeFolder, setTreeFolder] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const r = await fetch(`${API}/api/db-hotbackup`, { cache: 'no-store' })
      setData(await r.json())
    } catch (e) {
      setData({ error: String(e) })
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
    const t = setInterval(load, 300000) // 5분마다 갱신
    return () => clearInterval(t)
  }, [load])

  const d = data || {}
  const folders = d.folders || []

  return (
    <>
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <div className="card-icon">💾</div> DB HotBackup
            {d.host && (
              <span style={{ fontSize: 11, fontWeight: 400, color: 'var(--fg-muted)', marginLeft: 8, fontFamily: 'ui-monospace,monospace' }}>
                {d.host} · {d.base}
              </span>
            )}
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {d.total_gb && d.total_gb !== '-' && (
              <span className="hb-total-badge">전체 {d.total_gb}</span>
            )}
            <button className="btn btn-ghost btn-sm" onClick={load} disabled={loading}>
              {loading ? '…' : '↻ 새로고침'}
            </button>
          </div>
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
              <div
                key={f.name}
                className="hb-folder-item"
                onDoubleClick={() => setTreeFolder(f.name)}
                title="더블클릭 → 내부 파일 트리 보기"
              >
                <span className="hb-folder-icon">📁</span>
                <span className="hb-folder-name">{f.name}</span>
                <span className="hb-folder-size">{f.size_gb} GB</span>
                {f.mtime_str && <span className="hb-folder-mtime">{f.mtime_str}</span>}
                <span className="hb-folder-hint">더블클릭</span>
              </div>
            ))}
          </div>
        )}

        {d.checked && (
          <div style={{ padding: '4px 18px 8px', fontSize: 11, color: 'var(--fg-subtle)' }}>
            수집: {d.checked}
          </div>
        )}
      </div>

      {treeFolder && (
        <TreeModal
          folder={treeFolder}
          basePath={`${d.base}/${treeFolder}`}
          onClose={() => setTreeFolder(null)}
        />
      )}
    </>
  )
}
