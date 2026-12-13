import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [
    react(),
    {
      name: 'isolated-browser-host-shutdown',
      configureServer(server) {
        server.middlewares.use('/__test__/shutdown-vite', (_req, res) => {
          res.end('stopped')
          setTimeout(async () => {
            await server.close()
            process.exit(0)
          }, 100)
        })
      },
    },
  ],
  server: {
    hmr: false,
    proxy: {
      '/api': 'http://127.0.0.1:5091',
      '/p': 'http://127.0.0.1:5091',
      '/__test__': 'http://127.0.0.1:5091',
    },
  },
})
