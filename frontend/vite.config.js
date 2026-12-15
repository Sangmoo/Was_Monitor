import { defineConfig, createLogger } from 'vite'
import react from '@vitejs/plugin-react'

// ─── 프록시 오류 로그 억제 ────────────────────────────────────────────────
// 백엔드(8088)가 재시작 중이거나 내려가 있으면 대시보드의 모든 폴링 요청이
// "http proxy error" + 스택트레이스를 찍어 콘솔이 계속 밀린다.
// 30초에 한 줄로 요약해서 출력한다.
const PROXY_LOG_INTERVAL_MS = 30000
const logger = createLogger()
const baseError = logger.error
let lastProxyLog = 0
let suppressed = 0
logger.error = (msg, options) => {
  if (typeof msg === 'string' && /(http|ws) proxy error/.test(msg)) {
    const now = Date.now()
    if (now - lastProxyLog < PROXY_LOG_INTERVAL_MS) { suppressed++; return }
    const firstLine = msg.split('\n')[0]
    const cause = options?.error?.code || options?.error?.message || ''
    const extra = suppressed ? ` (최근 ${PROXY_LOG_INTERVAL_MS / 1000}초간 ${suppressed}건 생략)` : ''
    suppressed = 0
    lastProxyLog = now
    baseError(`${firstLine} ${cause} → 백엔드(127.0.0.1:8088) 실행 여부를 확인하세요${extra}`,
              { timestamp: true })
    return
  }
  baseError(msg, options)
}

export default defineConfig({
  plugins: [react()],
  customLogger: logger,
  clearScreen: false,
  server: {
    host: true,         // 0.0.0.0 바인딩: localhost 뿐 아니라 LAN IP(192.168.x.x)로도 접속 허용
    port: 80,
    strictPort: true,   // 80 포트가 사용 중이면 다른 포트로 넘어가지 않고 오류
    proxy: {
      // 개발 시 백엔드 API 프록시 (REST + SSE + WebSocket)
      '/api': {
        // 127.0.0.1 고정: localhost 가 IPv6(::1)로 해석되어 WS 업그레이드가 거부되는 문제 방지
        target: 'http://127.0.0.1:8088',
        changeOrigin: true,
        ws: true,   // WAS 터미널 WebSocket(/api/was-term/*) 프록시
      },
    },
  },
})
