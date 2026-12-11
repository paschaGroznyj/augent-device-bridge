import { defineConfig } from 'vite';

// Сборка кладётся прямо в python-пакет: PyInstaller забирает device_bridge/web.
export default defineConfig({
  base: './',
  build: {
    outDir: '../device_bridge/web',
    emptyOutDir: true,
    assetsDir: 'assets',
    target: 'es2020',
  },
});
