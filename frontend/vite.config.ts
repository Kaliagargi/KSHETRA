import react from '@vitejs/plugin-react';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { defineConfig, type Plugin } from 'vite';

/** Writes sw.js with the list of files the app needs to open without a connection. */
function offline(): Plugin {
  return {
    name: 'offline',
    apply: 'build',
    generateBundle(_, bundle) {
      const files = Object.keys(bundle).filter((f) =>
        /\.(js|css)$/.test(f) ? !/map/i.test(f) : /(gujarati-gujarati|devanagari-devanagari|noto-sans-latin)-wght-normal.*woff2$/.test(f),
      );
      const list = ['/', '/manifest.webmanifest', '/icon.svg', ...files.map((f) => '/' + f)];
      const source = readFileSync('src/sw.js', 'utf8');
      const version = createHash('sha256').update(list.join() + source).digest('hex').slice(0, 12);
      this.emitFile({
        type: 'asset',
        fileName: 'sw.js',
        source: source.replace('__FILES__', JSON.stringify(list)).replace('__VERSION__', version),
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), offline()],
  server: { proxy: { '/api': 'http://localhost:8000' } },
  build: { assetsInlineLimit: 0 }, // the page's security policy does not allow fonts inside the stylesheet
  worker: { format: 'es' },
  test: { include: ['src/**/*.test.ts'] },
} as Parameters<typeof defineConfig>[0]);
