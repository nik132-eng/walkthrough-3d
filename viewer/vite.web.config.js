// Build for apps/web: fixed file names (the page links them), no public/ copy (house files stay private).
import { defineConfig } from 'vite';

export default defineConfig({
  base: '/viewer/',
  publicDir: false,
  build: {
    outDir: '../apps/web/public/viewer',
    emptyOutDir: true,
    cssCodeSplit: false,
    rollupOptions: {
      input: 'src/web.js',
      output: {
        entryFileNames: 'viewer.js',
        chunkFileNames: 'chunks/[name]-[hash].js',
        assetFileNames: (a) => (a.names?.[0]?.endsWith('.css') ? 'viewer.css' : 'assets/[name]-[hash][extname]'),
      },
    },
  },
});
