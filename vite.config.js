import { defineConfig } from 'vite';
import { fileURLToPath } from 'node:url';

export default defineConfig({
  base: process.env.VITE_BASE_PATH || './',
  server: {
    watch: {
      ignored: ['**/artifacts/**', '**/reference/**', '**/.tools/**'],
    },
  },
  build: {
    rollupOptions: {
      input: {
        main: fileURLToPath(new URL('./index.html', import.meta.url)),
        reconstruction: fileURLToPath(new URL('./reconstruction.html', import.meta.url)),
        structure: fileURLToPath(new URL('./structure.html', import.meta.url)),
        panorama: fileURLToPath(new URL('./panorama.html', import.meta.url)),
        detail: fileURLToPath(new URL('./detail.html', import.meta.url)),
      },
    },
  },
});
