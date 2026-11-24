// The client's build, dev server and tests (Vitest). In development the API is reached through /api, proxied to
// API_TARGET (default http://127.0.0.1:8000, where `uvicorn app.main:app` listens); `vite preview` proxies the same
// way (its proxy is the server's); a build calls VITE_API_URL.
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: process.env.API_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
  },
});
