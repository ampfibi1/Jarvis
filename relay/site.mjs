// Copies the browser version of JARVIS (`npm run build:web` in apps/mobile) to site/,
// with the headers that the PC program sends too (api/webapp.py).
import { cpSync, existsSync, rmSync, writeFileSync } from 'node:fs';

const from = new URL('../apps/desktop/src/jarvis_desktop/web/', import.meta.url);
const to = new URL('./site/', import.meta.url);
if (!existsSync(new URL('index.html', from))) {
  console.error('Build the browser app first: cd ../apps/mobile && npm ci && npm run build:web');
  process.exit(1);
}
rmSync(to, { recursive: true, force: true });
cpSync(from, to, { recursive: true });
const policy = [
  "default-src 'none'",
  "script-src 'self' 'wasm-unsafe-eval'", // the QR reader is WebAssembly, no eval()
  "style-src 'self' 'unsafe-inline'", // react-native-web writes style elements
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "media-src 'self' data: blob:",
  // The two AI services: only with an AI key that the user put into this browser.
  "connect-src 'self' blob: https://generativelanguage.googleapis.com https://openrouter.ai",
  "manifest-src 'self'",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'none'",
].join('; ');
// No long Cache-Control: while an update spreads, a new file can be missing for a moment
// and the start page comes instead of it. Browsers must ask again the next time.
writeFileSync(
  new URL('_headers', to),
  `/*
  Content-Security-Policy: ${policy}
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: no-referrer
  Permissions-Policy: microphone=(self), camera=(self), geolocation=()
  Strict-Transport-Security: max-age=31536000
`,
);
