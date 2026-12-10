import { resolve } from 'node:path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  base: '/',
  publicDir: resolve(import.meta.dirname, 'legacy'),
  plugins: [
    react(),
    {
      name: 'legacy-index-routes',
      configureServer(server) {
        server.middlewares.use((req, _res, next) => {
          const pathname = req.url?.split('?', 1)[0];
          const indexPath = pathname === '/' ? '/index.html' : pathname === '/pages/' ? '/pages/index.html'
            : /^\/pages\/cards\/[A-Za-z0-9_-]+\.html$/.test(pathname) ? '/pages/takahashi-card.html' : null;
          if (indexPath) req.url = indexPath + req.url.slice(pathname.length);
          next();
        });
      },
    },
  ],
  server: {
    proxy: {
      '/api': {
        target: process.env.API_PROXY_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    rolldownOptions: {
      input: {
        actions: resolve(import.meta.dirname, 'pages/takahashi-actions.html'),
        gacha: resolve(import.meta.dirname, 'pages/takahashi-gacha.html'),
        card: resolve(import.meta.dirname, 'pages/takahashi-card.html'),
      },
    },
  },
});
