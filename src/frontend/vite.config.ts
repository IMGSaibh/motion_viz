import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'

export default defineConfig(async () => {
  
  const { default: checker } = await import('vite-plugin-checker')

  return {
    root: '.',
    plugins: [
      react(),
      checker({ typescript: true })
    ],

    resolve: {
      alias: {
        '@': path.resolve(__dirname, 'src')
      }
    },

    server: {
      host: '0.0.0.0',
      port: 5173,
      open: true,
      proxy: {
        '/api_list_files': 'http://127.0.0.1:8000',
        '/api_file_upload': 'http://127.0.0.1:8000',
        '/api_file_delete': 'http://127.0.0.1:8000',
        '/api_motion_descriptor': 'http://127.0.0.1:8000',
        '/api_motionstack': 'http://127.0.0.1:8000',
        '/api_save_labels': 'http://127.0.0.1:8000',
        '/api_download_labels': 'http://127.0.0.1:8000',
        '/api_label_load': 'http://127.0.0.1:8000',
        '/data': 'http://127.0.0.1:8000',
        '/favicon.ico': 'http://127.0.0.1:8000'
      }
    },

    build: {
      outDir: 'dist',
      emptyOutDir: true,
      sourcemap: true
    }
  }
})
