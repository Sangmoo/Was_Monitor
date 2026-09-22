import { useState, useRef, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

const ANALYSIS_CATEGORIES = [
  { key: 'oom',       label: 'OOM',        cls: 'danger'  },
  { key: 'exception', label: 'Exception',  cls: 'danger'  },
  { key: 'error',     label: 'ERROR',      cls: 'warning' },
  { key: 'warning',   label: 'WARNING',    cls: 'info'    },
  { key: 'ora',       label: 'ORA-',       cls: 'warning' },
]

const _ANALYSIS_KEYWORDS = {
  oom:       'OutOfMemoryError',
  exception: 'Exception',
  error:     'ERROR',
  warning:   'WARNING',
  ora:       'ORA-',
}

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]))
}

function buildLogHtml(raw, profile, filter) {
  let text = raw || ''
  if (filter) {
    const kw = filter.toLowerCase()
    text = text.split('\n').filter(l => l.toLowerCase().includes(kw)).join('\n')
  }
  let html = escapeHtml(text)
  const rules = {
    oom: [{re:/(OutOfMemoryError|Java heap space|GC overhead limit exceeded|Killed process)/gi, cls:'hl1'}],
    ora: [{re:/(ORA-\d{5}:[^\n]*)/g, cls:'hl2'}],
    err: [{re:/\b(ERROR|Exception|SEVERE|FATAL)\b/gi, cls:'hl3'}],
    mix: [
      {re:/(ORA-\d{5}:[^\n]*)/g, cls:'hl2'},
      {re:/(OutOfMemoryError|Java heap space|GC overhead limit exceeded|Killed process)/gi, cls:'hl1'},
      {re:/\b(ERROR|Exception|SEVERE|FATAL|Caused)\b/gi, cls:'hl3'},
    ],
  }[profile] || []
  rules.forEach(r => { html = html.replace(r.re, m => `<mark class="${r.cls}">${m}</mark>`) })
  return html
}

// ─── 단일 로그 패인 ───────────────────────────────────────────────────────────
function LogPane({ compact = false }) {
  const [wasName, setWasName]   = useState('was1-1')
  const [logLines, setLogLines] = useState('200')
  const [filter, setFilter]     = useState('')
  const [profile, setProfile]   = useState('none')
  const [info, setInfo]         = useState('준비됨')
  const [logRaw, setLogRaw]     = useState('')
  const [analysis, setAnalysis] = useState(null)
  const [analysisLoading, setAnalysisLoading] = useState(false)
  const timerRef    = useRef(null)
  const logBodyRef  = useRef(null)

  const render = useCallback((raw, prof, filt) => {
    if (logBodyRef.current) {
      logBodyRef.current.innerHTML = buildLogHtml(raw, prof, filt)
      const p = logBodyRef.current.parentElement
      if (p) p.scrollTop = p.scrollHeight
    }
  }, [])

  async function fetchLog() {
    const lines = parseInt(logLines || '200', 10)
    try {
      const r = await fetch(`${API}/api/ssh/logview?was=${encodeURIComponent(wasName)}&lines=${lines}`, {cache:'no-store'})
      const j = await r.json()
      setInfo(`✓ ${j.host}  |  ${j.lines}줄  |  exit: ${j.exit}`)
      let out = ''
      if (j.stderr) out += '[stderr] ' + j.stderr + '\n'
      if (j.stdout) out += j.stdout + (j.stdout.endsWith('\n') ? '' : '\n')
      setLogRaw(out)
      render(out, profile, filter)
    } catch(e) { setInfo(`오류: ${e}`) }
  }

  function startPolling() {
    stopPolling()
    setInfo('폴링 시작…')
    fetchLog()
    timerRef.current = setInterval(fetchLog, 3000)
  }

  function stopPolling() {
    if (timerRef.current) { clearInterval(timerRef.current); timerRef.current = null }
    setInfo('중지됨')
  }

  function clearLog() {
    setLogRaw('')
    if (logBodyRef.current) logBodyRef.current.innerHTML = ''
  }

  async function analyzeLog() {
    setAnalysisLoading(true)
    setAnalysis(null)
    try {
      const r = await fetch(`${API}/api/log-analysis?was=${encodeURIComponent(wasName)}&lines=2000`, { cache: 'no-store' })
      const j = await r.json()
      setAnalysis(j)
    } catch(e) { setAnalysis({ error: String(e) }) }
    finally { setAnalysisLoading(false) }
  }

  function onProfileChange(e) { const v = e.target.value; setProfile(v); render(logRaw, v, filter) }
  function onFilterChange(e)  { const v = e.target.value; setFilter(v);  render(logRaw, profile, v) }

  const termHeight = compact ? { minHeight: 240, maxHeight: 380 } : { minHeight: 320, maxHeight: 520 }

  return (
    <div className={`log-pane${compact ? ' log-pane-compact' : ''}`}>
      {/* Toolbar */}
      <div className="log-toolbar">
        <label>WAS</label>
        <select className="form-select" value={wasName} onChange={e => setWasName(e.target.value)}>
          <option value="was1-1">was1-1</option>
          <option value="was1-2">was1-2</option>
          <option value="was2-1">was2-1</option>
          <option value="was2-2">was2-2</option>
        </select>

        <label>라인</label>
        <input className="form-input form-input-sm" type="text" value={logLines}
          onChange={e => setLogLines(e.target.value)} />

        <label>필터</label>
        <input className="form-input" type="text" value={filter}
          onChange={onFilterChange} placeholder="키워드 (옵션)" style={{minWidth: compact ? 80 : 140}} />

        {!compact && (
          <>
            <label>하이라이트</label>
            <select className="form-select" value={profile} onChange={onProfileChange}>
              <option value="none">없음</option>
              <option value="oom">OOM</option>
              <option value="ora">ORA-</option>
              <option value="err">ERROR</option>
              <option value="mix">혼합</option>
            </select>
          </>
        )}

        <button className="btn btn-start btn-sm" onClick={startPolling}>▶</button>
        <button className="btn btn-ghost btn-sm" onClick={stopPolling}>⏸</button>
        <button className="btn btn-ghost btn-sm" onClick={clearLog} title="초기화">🗑</button>
        <button className="btn btn-log btn-sm" onClick={analyzeLog} disabled={analysisLoading} title="오류 분석">
          {analysisLoading ? <span className="spinner" style={{width:12,height:12}} /> : '🔍'}
        </button>
      </div>

      {/* Status */}
      <div className="log-status">{info}</div>

      {/* Analysis results */}
      {analysis && (
        <div className="log-analysis-panel">
          {analysis.error ? (
            <span className="log-analysis-error">오류: {analysis.error}</span>
          ) : (
            <>
              <span className="log-analysis-meta">최근 {analysis.lines_checked}줄 ({analysis.was})</span>
              <div className="log-analysis-badges">
                {ANALYSIS_CATEGORIES.map(c => {
                  const cnt = analysis.counts?.[c.key] ?? 0
                  const kw = _ANALYSIS_KEYWORDS[c.key]
                  return (
                    <button
                      key={c.key}
                      className={`log-analysis-badge badge-${c.cls}${cnt === 0 ? ' badge-zero' : ''}`}
                      disabled={cnt === 0}
                      onClick={() => { if (cnt > 0) { setFilter(kw); render(logRaw, profile, kw) } }}
                      title={cnt > 0 ? `"${kw}" 으로 필터링` : '해당 없음'}
                    >
                      {c.label} <strong>{cnt}</strong>
                    </button>
                  )
                })}
              </div>
            </>
          )}
          <button className="log-analysis-close" onClick={() => setAnalysis(null)}>✕</button>
        </div>
      )}

      {/* Terminal output */}
      <div className="terminal" style={{borderRadius:0,border:'none',borderTop:'1px solid rgba(255,255,255,0.06)'}}>
        <div className="terminal-body" style={termHeight}>
          <div ref={logBodyRef} className="loghtml" />
          {logRaw === '' && (
            <span className="t-dim">▶ 시작 버튼을 누르면 로그가 표시됩니다.</span>
          )}
        </div>
      </div>
    </div>
  )
}

// ─── 메인 뷰어 ────────────────────────────────────────────────────────────────
export default function LogViewer() {
  const [split, setSplit] = useState(false)

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><div className="card-icon">📋</div> 로그 뷰어 (SSH poll)</div>
        <button
          className={`btn btn-sm${split ? ' btn-primary' : ' btn-ghost'}`}
          onClick={() => setSplit(v => !v)}
          title="두 서버 로그를 나란히 표시"
        >
          ⊞ 분할 뷰
        </button>
      </div>

      {split ? (
        <div className="log-split-wrap">
          <LogPane compact />
          <div className="log-split-divider" />
          <LogPane compact />
        </div>
      ) : (
        <LogPane />
      )}
    </div>
  )
}
