import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { viteSingleFile } from 'vite-plugin-singlefile'
const server = {
  host: '127.0.0.1',
  port: 5187,
  strictPort: true,
  proxy: { '/api': { target: 'http://127.0.0.1:8197' } },
}
export default defineConfig({
  plugins: [react(), viteSingleFile()],
  base: './',
  server,
  preview: server,
  build: { target: 'es2022', chunkSizeWarningLimit: 1800 },
})
