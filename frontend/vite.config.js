import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')

  return {
    plugins: [react()],

    resolve: {
      alias: {
        // `@/` maps to `src/` — use in imports: `import X from '@/components/X'`
        '@': path.resolve(__dirname, './src'),
      },
    },

    server: {
      port: 5173,
      // Proxy API calls during development so the browser never hits CORS.
      // With VITE_API_BASE_URL set, the axios instance calls the target directly.
      // Without it, axios uses a relative URL `/api/v1/...` and this proxy catches it.
      proxy: {
        '/api': {
          target: env.VITE_API_BASE_URL || 'http://localhost:8000',
          changeOrigin: true,
          secure: false,
        },
      },
    },

    build: {
      outDir: 'dist',
      sourcemap: mode !== 'production',
      // Separate vendor chunks so browser caching benefits from stable hashes
      rollupOptions: {
        output: {
          manualChunks: {
            'react-vendor':  ['react', 'react-dom', 'react-router-dom'],
            'query-vendor':  ['@tanstack/react-query'],
            'ui-vendor':     ['recharts', 'lucide-react', 'react-hot-toast'],
            'form-vendor':   ['react-hook-form', '@hookform/resolvers', 'zod'],
          },
        },
      },
    },
  }
})
