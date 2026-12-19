import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

// The dev server proxies /api to the backend so the browser has one origin.
// VITE_API_PROXY_TARGET: backend origin (dev 8125, test 9125).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8125'
  const port = Number(env.VITE_PORT || 5125)
  return {
    plugins: [react()],
    server: { host: '127.0.0.1', port, strictPort: true, proxy: { '/api': { target, changeOrigin: false } } },
    preview: { host: '127.0.0.1', port, strictPort: true, proxy: { '/api': { target, changeOrigin: false } } },
  }
})
