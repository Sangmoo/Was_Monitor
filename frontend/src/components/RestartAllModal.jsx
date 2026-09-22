import { useState, useEffect, useRef, useCallback } from 'react'

const API = import.meta.env.VITE_API_URL || ''

// 튜닝 파라미터
const UP_TIMEOUT_MS    = 300000 // START 후 '정상(wasUp=true)' 대기 최대 시간 (5분)
const DOWN_TIMEOUT_MS  = 180000 // STOP 후 '완전 종료(wasUp=false)' 대기 최대 시간 (3분)
const POLL_INTERVAL_MS = 3000   // 상태 폴링 주기
const STOP_START_GAP_MS = 3000  // 종료 확인 후 START 전 여유 대기

async function jget(url) {
  const r = await fetch(API + url, { cache: 'no-store' })
  return r.json()
}

// 단계 표시용 라벨/아이콘
const STATE_META = {
  pending:  { icon: '○', label: '대기',       color: 'var(--fg-subtle)' },
  stopping: { icon: '⏹', label: 'STOP 중',    color: 'var(--danger)' },
  stopwait: { icon: '⏳', label: '종료 확인',  color: 'var(--danger)' },
  killing:  { icon: '💀', label: 'KILL 중',    color: 'var(--danger)' },
  starting: { icon: '▶', label: 'START 중',   color: 'var(--warning)' },
  waiting:  { icon: '⏳', label: '정상 대기',  color: 'var(--warning)' },
  done:     { icon: '✅', label: '완료',       color: 'var(--success)' },
  failed:   { icon: '⚠', label: '실패',       color: 'var(--danger)' },
  aborted:  { icon: '⏸', label: '중지됨',     color: 'var(--fg-subtle)' },
}

export default function RestartAllModal({ wasNames, onClose, onDone }) {
  // phase: confirm | running | done | aborted | error
  const [phase, setPhase]   = useState('confirm')
  const [current, setCurrent] = useState(-1)
  const [steps, setSteps]   = useState(() => wasNames.map(n => ({ name: n, state: 'pending', detail: '' })))
  const [lines, setLines]   = useState([])

  const bodyRef   = useRef(null)
  const esRef     = useRef(null)
  const abortRef  = useRef(false)
  const mountedRef = useRef(true)

  const appendLine = useCallback((text) => {
    const cls = /\[stderr\]|\[에러\]|⚠/.test(text) ? 't-err'
              : /\[exit\]|===|▶|⏹|✅|⏳|⏸/.test(text) ? 't-info' : ''
    setLines(prev => [...prev, { text, cls }])
  }, [])

  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = bodyRef.current.scrollHeight
  }, [lines])

  // 언마운트 시 진행 중이면 안전하게 중단
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      abortRef.current = true
      if (esRef.current) { try { esRef.current.close() } catch {} esRef.current = null }
    }
  }, [])

  const setStepState = (idx, state, detail = '') =>
    setSteps(prev => prev.map((s, i) => i === idx ? { ...s, state, detail } : s))

  // ── SSH 액션(STOP/START) 스트림을 Promise로 래핑 ──
  // 서버 제너레이터가 끝나면 연결이 닫히고 onerror 가 발생 → 그 시점을 '완료'로 간주.
  // (EventSource 자동 재접속을 막기 위해 반드시 close 호출)
  function runAction(was, action) {
    return new Promise((resolve) => {
      const es = new EventSource(`${API}/api/ssh/stream?was=${encodeURIComponent(was)}&action=${encodeURIComponent(action)}`)
      esRef.current = es
      let settled = false
      const finish = () => {
        if (settled) return
        settled = true
        try { es.close() } catch {}
        if (esRef.current === es) esRef.current = null
        resolve()
      }
      es.onmessage = (ev) => {
        if (ev.data && ev.data.trim() !== '') appendLine(`   ${ev.data}`)
      }
      es.onerror = () => finish()
    })
  }

  // 중단 가능한 sleep
  function sleepAbortable(ms) {
    return new Promise((resolve) => {
      const startT = Date.now()
      const tick = () => {
        if (abortRef.current || Date.now() - startT >= ms) return resolve()
        setTimeout(tick, 200)
      }
      tick()
    })
  }

  // 대상 WAS 가 '정상(wasUp=true)' 이 될 때까지 폴링
  async function waitUntilUp(was) {
    const startT = Date.now()
    while (!abortRef.current && Date.now() - startT < UP_TIMEOUT_MS) {
      try {
        const d = await jget('/api/status?force=1')
        const item = (d.list || []).find(x => x.name === was)
        if (item && item.wasUp) return true
      } catch { /* 폴링 실패는 무시하고 재시도 */ }
      await sleepAbortable(POLL_INTERVAL_MS)
    }
    return false
  }

  // 대상 WAS 가 '완전 종료(wasUp=false)' 될 때까지 폴링
  // (STOP 스크립트가 종료 명령만 던지고 즉시 리턴하는 경우까지 대비)
  async function waitUntilDown(was) {
    const startT = Date.now()
    while (!abortRef.current && Date.now() - startT < DOWN_TIMEOUT_MS) {
      try {
        const d = await jget('/api/status?force=1')
        const item = (d.list || []).find(x => x.name === was)
        if (item && !item.wasUp) return true
      } catch { /* 폴링 실패는 무시하고 재시도 */ }
      await sleepAbortable(POLL_INTERVAL_MS)
    }
    return false
  }

  // KILL 실행 후 완전 종료까지 대기. 성공 시 true.
  async function killAndWaitDown(was, i) {
    setStepState(i, 'killing')
    appendLine(`💀 [${was}] KILL 실행`)
    await runAction(was, 'KILL')
    if (abortRef.current) return false
    setStepState(i, 'stopwait')
    appendLine(`⏳ [${was}] KILL 후 완전 종료 대기 중…`)
    return await waitUntilDown(was)
  }

  // WAS 1대 재기동. 반환: 'ok' | 'aborted' | 'failed'
  async function restartOne(i, was) {
    // 1) STOP (스크립트 실행)
    setStepState(i, 'stopping')
    appendLine(`▶ [${was}] STOP 실행`)
    await runAction(was, 'STOP')
    if (abortRef.current) return 'aborted'

    // 2) 완전 종료 확인 — 실패 시 KILL
    setStepState(i, 'stopwait')
    appendLine(`⏳ [${was}] 완전 종료(wasUp=false) 대기 중…`)
    let down = await waitUntilDown(was)
    if (abortRef.current) return 'aborted'
    if (!down) {
      appendLine(`⚠ [${was}] ${Math.round(DOWN_TIMEOUT_MS/1000)}초 내 정상 종료 실패 — KILL 시도`)
      down = await killAndWaitDown(was, i)
      if (abortRef.current) return 'aborted'
      if (!down) {
        setStepState(i, 'failed', '종료 실패')
        appendLine(`⚠ [${was}] KILL 후에도 종료 확인 실패 — 전체 재기동 중단`)
        return 'failed'
      }
    }
    appendLine(`⏹ [${was}] 종료 확인 완료`)
    await sleepAbortable(STOP_START_GAP_MS)
    if (abortRef.current) return 'aborted'

    // 3) START → 정상 확인
    setStepState(i, 'starting')
    appendLine(`▶ [${was}] START 실행`)
    await runAction(was, 'START')
    if (abortRef.current) return 'aborted'

    setStepState(i, 'waiting')
    appendLine(`⏳ [${was}] 정상(wasUp) 상태 대기 중… (최대 ${Math.round(UP_TIMEOUT_MS/60000)}분)`)
    const up = await waitUntilUp(was)
    if (abortRef.current) return 'aborted'

    if (up) {
      setStepState(i, 'done', '정상')
      appendLine(`✅ [${was}] 정상 확인 — 다음 WAS 진행`)
      return 'ok'
    }
    // 4) START 후 5분 내 정상 표시 안 됨 → 재시도 없이 중단, 사용자 직접 확인 요청
    setStepState(i, 'failed', '정상 확인 실패')
    appendLine(`⚠ [${was}] START 후 ${Math.round(UP_TIMEOUT_MS/60000)}분 내 정상 표시가 확인되지 않았습니다 — 전체 재기동 중단`)
    appendLine(`⚠ [${was}] 서버 상태를 직접 확인해 주세요.`)
    return 'failed'
  }

  // ── 전체 재기동 오케스트레이션 ──
  async function runAll() {
    abortRef.current = false
    setPhase('running')
    appendLine(`=== 전체 재기동 시작: ${wasNames.join(' → ')} ===`)

    for (let i = 0; i < wasNames.length; i++) {
      if (abortRef.current) break
      const was = wasNames[i]
      setCurrent(i)

      const res = await restartOne(i, was)
      if (res === 'aborted') { setStepState(i, 'aborted'); break }
      if (res === 'failed')  { setPhase('error'); if (onDone) onDone(); return }
      // 'ok' → 다음 WAS 진행
    }

    if (abortRef.current) {
      appendLine('⏸ 사용자에 의해 중지되었습니다.')
      setPhase('aborted')
    } else {
      appendLine('=== 전체 재기동 완료 ===')
      setPhase('done')
    }
    if (onDone) onDone()
  }

  // 중지 요청
  function abort() {
    if (abortRef.current) return
    abortRef.current = true
    appendLine('⏸ 중지 요청됨 — 현재 단계 종료 후 정지합니다.')
    if (esRef.current) { try { esRef.current.close() } catch {} esRef.current = null }
    // onerror 로 인해 진행 중이던 runAction 이 resolve → 루프가 abortRef 확인 후 정지
  }

  const running = phase === 'running'

  function handleClose() {
    if (running) {
      if (!window.confirm('전체 재기동이 진행 중입니다. 중지하고 창을 닫을까요?')) return
      abortRef.current = true
      if (esRef.current) { try { esRef.current.close() } catch {} esRef.current = null }
    }
    onClose()
  }

  return (
    <div className="modal-backdrop" onClick={e => { if (e.target === e.currentTarget) handleClose() }}>
      <div className="modal-box">
        <div className="modal-header">
          <div className="modal-title">🔄 WAS 전체 재기동</div>
          <div className="modal-header-right">
            <button className="modal-close" onClick={handleClose}>✕ 닫기</button>
          </div>
        </div>

        <div className="modal-body">
          {/* 진행 단계 */}
          <div className="restart-steps">
            {steps.map((s, i) => {
              const meta = STATE_META[s.state] || STATE_META.pending
              const active = i === current && running
              return (
                <div key={s.name} className={`restart-step${active ? ' active' : ''}`}>
                  <span className="restart-step-icon" style={{ color: meta.color }}>{meta.icon}</span>
                  <span className="restart-step-name">{s.name}</span>
                  <span className="restart-step-state" style={{ color: meta.color }}>
                    {meta.label}{s.detail ? ` · ${s.detail}` : ''}
                  </span>
                  {i < steps.length - 1 && <span className="restart-step-arrow">→</span>}
                </div>
              )
            })}
          </div>

          {/* 컨트롤 바 */}
          <div className="action-bar">
            {phase === 'confirm' && (
              <>
                <span className="action-status">
                  {wasNames.join(' → ')} 순서로 STOP → (종료 확인) → START → 정상 확인 후 다음 WAS를 재기동합니다.
                  종료가 안 되면 KILL로 강제 종료하며, START 후 5분 내 정상 표시가 없으면 중단합니다.
                </span>
                <div className="action-sep" />
                <button className="btn btn-start btn-sm" onClick={runAll}>▶ 재기동 시작</button>
                <button className="btn btn-ghost btn-sm" onClick={onClose}>취소</button>
              </>
            )}
            {running && (
              <>
                <span className="action-status">
                  진행 중… {current >= 0 ? `(${current + 1}/${wasNames.length}) ${wasNames[current]}` : ''}
                </span>
                <div className="action-sep" />
                <button className="btn btn-stop btn-sm" onClick={abort}>⏹ 중지</button>
              </>
            )}
            {(phase === 'done' || phase === 'aborted' || phase === 'error') && (
              <>
                <span className="action-status">
                  {phase === 'done' ? '✅ 전체 재기동 완료' : phase === 'aborted' ? '⏸ 중지됨' : '⚠ 정상 확인 실패로 중단됨 — 서버 상태를 직접 확인하세요'}
                </span>
                <div className="action-sep" />
                <button className="btn btn-ghost btn-sm" onClick={onClose}>닫기</button>
              </>
            )}
          </div>

          {/* 콘솔 */}
          <div className="terminal">
            <div className="terminal-bar">
              <div className="t-dot r" /><div className="t-dot y" /><div className="t-dot g" />
              <span className="t-bar-title">전체 재기동 로그</span>
            </div>
            <div className="terminal-body" ref={bodyRef}>
              {lines.length === 0 && (
                <span className="t-dim">‘재기동 시작’을 누르면 진행 로그가 여기에 표시됩니다…</span>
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
