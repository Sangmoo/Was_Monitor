import { useEffect, useRef, useState } from 'react'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'

/**
 * 단일 WAS 대화형 터미널 창.
 *  - xterm.js ↔ 백엔드 WebSocket(/api/was-term/<target>) ↔ paramiko invoke_shell
 *  - 서버→클라: 터미널 출력(바이너리) / 클라→서버: {type:'data'|'resize', ...}
 */
function WasTerminalPane({ target, label }) {
  const wrapRef = useRef(null)   // xterm 이 붙는 영역
  const termRef = useRef(null)
  const fitRef  = useRef(null)
  const wsRef   = useRef(null)
  const [status, setStatus] = useState('connecting') // connecting | open | closed | error
  const [nonce, setNonce]   = useState(0)             // 재연결 트리거

  useEffect(() => {
    const term = new Terminal({
      cursorBlink: true,
      fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, "D2Coding", monospace',
      fontSize: 13,
      lineHeight: 1.15,
      scrollback: 5000,
      theme: {
        background:  '#0d1117',
        foreground:  '#e6edf3',
        cursor:      '#58a6ff',
        selectionBackground: 'rgba(88,166,255,0.3)',
        black:  '#0d1117', red: '#f85149', green: '#3fb950', yellow: '#d29922',
        blue:   '#58a6ff', magenta: '#bc8cff', cyan: '#39c5cf', white: '#b1bac4',
      },
    })
    const fit = new FitAddon()
    term.loadAddon(fit)
    term.open(wrapRef.current)
    try { fit.fit() } catch { /* noop */ }
    termRef.current = term
    fitRef.current  = fit
    term.focus()

    // WebSocket 연결
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${location.host}/api/was-term/${target}`)
    ws.binaryType = 'arraybuffer'
    wsRef.current = ws
    setStatus('connecting')

    const sendResize = () => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'resize', cols: term.cols, rows: term.rows }))
      }
    }

    ws.onopen = () => {
      setStatus('open')
      try { fit.fit() } catch { /* noop */ }
      sendResize()
      term.focus()
    }
    ws.onmessage = (ev) => {
      if (typeof ev.data === 'string') term.write(ev.data)
      else term.write(new Uint8Array(ev.data))
    }
    ws.onclose = () => {
      setStatus('closed')
      term.write('\r\n\x1b[90m[연결 종료됨 — 재연결 버튼을 눌러 다시 연결하세요]\x1b[0m\r\n')
    }
    ws.onerror = () => setStatus('error')

    // 키 입력 → 서버
    const onDataDisp = term.onData((d) => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'data', data: d }))
      }
    })

    // 창 크기 변경 → 재fit + resize 통지
    const ro = new ResizeObserver(() => {
      try { fit.fit() } catch { /* noop */ }
      sendResize()
    })
    ro.observe(wrapRef.current)

    return () => {
      ro.disconnect()
      onDataDisp.dispose()
      try { ws.close() } catch { /* noop */ }
      term.dispose()
      wsRef.current = null
      termRef.current = null
    }
  }, [target, nonce])

  const dot =
    status === 'open'  ? 'var(--console-green)' :
    status === 'error' ? 'var(--console-red)'   :
    status === 'closed'? 'var(--console-muted)' : 'var(--console-yellow)'
  const statusText =
    status === 'open'  ? '연결됨' :
    status === 'error' ? '오류'   :
    status === 'closed'? '종료됨' : '연결 중…'

  return (
    <div className="wterm-pane">
      <div className="wterm-bar">
        <span className="wterm-title">{label}</span>
        <span className="wterm-status">
          <span className="wterm-dot" style={{ background: dot }} />
          {statusText}
        </span>
        <button
          className="wterm-reconnect"
          onClick={() => setNonce((n) => n + 1)}
          title="다시 연결"
        >
          ⟳ 재연결
        </button>
      </div>
      <div className="wterm-screen" ref={wrapRef} />
    </div>
  )
}

export default function WasTerminalPanel() {
  return (
    <div className="wterm-split">
      <WasTerminalPane target="was1" label="WAS1" />
      <WasTerminalPane target="was2" label="WAS2" />
    </div>
  )
}
