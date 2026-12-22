import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // Fonts stay as files: the content security policy does not allow data: fonts
  // Keeps both spellings of backdrop-filter, which older Safari and Chrome need
  build: { cssTarget: ['chrome111', 'safari16.4', 'firefox121'], chunkSizeWarningLimit: 900, assetsInlineLimit: 0 },
  server: { proxy: { '/api': 'http://localhost:8080' } },
})
