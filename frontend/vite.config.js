import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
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
