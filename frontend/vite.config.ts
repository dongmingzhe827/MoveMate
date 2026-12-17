import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue()],
  // 浏览器始终访问同源 /api。Vite 的预览服务也会沿用这条代理规则。
  server: {
    proxy: {
      '/api': process.env.MOVEMATE_BACKEND || 'http://127.0.0.1:18080',
    },
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
})
