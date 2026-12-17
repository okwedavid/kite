import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const proxy = { '/api/v1': { target: env.KITE_API_TARGET || 'http://127.0.0.1:8000', changeOrigin: true } }
  return { plugins: [react(), tailwind()], server: { proxy }, preview: { proxy } }
})
