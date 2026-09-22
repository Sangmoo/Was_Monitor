import { useState, useEffect, useRef, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

export default function WasModal({ wasName, initialAction, onClose }) {
  const [lines, setLines] = useState([])
  const [info, setInfo]   = useState('준비됨')
  const bodyRef           = useRef(null)
  const esRef             = useRef(null)
  const esLogRef          = useRef(null)

  const appendLine = useCallback((text) => {
    const cls = text.startsWith('[stderr]') || text.startsWith('[에러]') ? 't-err'
              : text.startsWith('[LOG STREAM]') || text.startsWith('[exit]') ? 't-info'
              : ''
    setLines(prev => [...prev, { text, cls }])
  }, [])

  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = bodyRef.current.scrollHeight
  }, [lines])

  useEffect(() => {
    const h = (e) => { if (e.key === 'Escape') { stopAll(); onClose() } }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  useEffect(() => {
    if (initialAction === 'LOG') startLogStream()
    else if (initialAction) runAction(initialAction)
    return () => stopAll()
  }, []) // eslint-disable-line

  function stopAll() {
    if (esRef.current)    { esRef.current.close();    esRef.current = null }
    if (esLogRef.current) { esLogRef.current.close(); esLogRef.current = null }
  }

  function runAction(action) {
    if (action === 'LOG') { startLogStream(); return }
    stopAll()
    const es = new EventSource(`${API}/api/ssh/stream?was=${encodeURIComponent(wasName)}&action=${encodeURIComponent(action)}`)
    esRef.current = es
    setInfo(`▶ ${wasName} — ${action}`)
    es.onmessage = (ev) => appendLine(ev.data)
    es.onerror   = () => { appendLine('[SSE] 스트림 종료'); es.close(); esRef.current = null }
  }

  function startLogStream(logLines = 200) {
    stopAll()
    const es = new EventSource(`${API}/api/ssh/logstream?was=${encodeURIComponent(wasName)}&lines=${logLines}`)
    esLogRef.current = es
    setInfo(`▶ ${wasName} — LOG 스트림 (tail -${logLines}F)`)
    es.onmessage = (ev) => appendLine(ev.data)
    es.onerror   = () => { appendLine('[SSE] 로그 스트림 종료'); stopAll(); setInfo('LOG 중지됨') }
  }

  function stopLog() {
    if (esLogRef.current) { esLogRef.current.close(); esLogRef.current = null }
    setInfo('LOG 중지됨')
  }

  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) { stopAll(); onClose() } }}>
      <div className="modal-box">
        <div className="modal-header">
          <div className="modal-title">🖥️ WAS 제어 — {wasName}</div>
          <div className="modal-header-right">
            <button className="btn btn-ghost btn-sm" onClick={() => setLines([])}>🗑 콘솔 지우기</button>
            <button className="modal-close" onClick={() => { stopAll(); onClose() }}>✕ 닫기</button>
          </div>
        </div>

        <div className="modal-body">
          {/* Action buttons */}
          <div className="action-bar">
            <button className="btn btn-stop  btn-sm" onClick={() => runAction('STOP')}>⏹ STOP</button>
            <button className="btn btn-start btn-sm" onClick={() => runAction('START')}>▶ START</button>
            <button className="btn btn-kill  btn-sm" onClick={() => runAction('KILL')}>💀 KILL</button>
            <div className="action-sep" />
            <button className="btn btn-log   btn-sm" onClick={() => startLogStream()}>📋 LOG 시작</button>
            <button className="btn btn-ghost btn-sm" onClick={stopLog}>⏸ LOG 중지</button>
            <div className="action-sep" />
            <span className="action-status">{info}</span>
          </div>

          {/* Terminal */}
          <div className="terminal">
            <div className="terminal-bar">
              <div className="t-dot r"/><div className="t-dot y"/><div className="t-dot g"/>
              <span className="t-bar-title">ssh://{wasName}</span>
            </div>
            <div className="terminal-body" ref={bodyRef}>
              {lines.length === 0 && (
                <span className="t-dim">명령을 선택하면 여기에 출력됩니다…</span>
              )}
              {lines.map((l, i) => (
                <div key={i} className={l.cls}>{l.text}</div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
