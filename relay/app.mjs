// Puts the newest small update of the Android app into site/app, next to the browser version
// (run site.mjs first). The app asks for it at /app/update; see src/index.ts.
//
//   JARVIS_UPDATE_KEY=<private-key.pem> npm run app
//
// The key never goes into the repository, to GitHub or to Cloudflare. The app takes only what
// it signed: whoever controls the server cannot change the app on people's phones.
import { execFileSync } from 'node:child_process';
import { createHash, createPrivateKey, createPublicKey, sign, verify, X509Certificate } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const mobile = fileURLToPath(new URL('../apps/mobile/', import.meta.url));
const site = fileURLToPath(new URL('./site/', import.meta.url));
const stop = (why) => {
  console.error(why);
  process.exit(1);
};

const keyFile = process.env.JARVIS_UPDATE_KEY;
if (!keyFile || !existsSync(keyFile)) stop('JARVIS_UPDATE_KEY must name the file with the private key.');
const key = createPrivateKey(readFileSync(keyFile));
const certificate = resolve(mobile, process.env.JARVIS_UPDATE_CERT || 'certs/updates.pem');
if (!existsSync(certificate)) stop(`${certificate} is missing: the app would take no updates.`);
const { publicKey } = new X509Certificate(readFileSync(certificate));
if (!publicKey.equals(createPublicKey(key))) stop('This key does not belong to the certificate in the app.');
if (!existsSync(join(site, 'index.html'))) stop('First: npm run site');

const expo = (args, options = {}) =>
  execFileSync(process.execPath, [join(mobile, 'node_modules/expo/bin/cli'), ...args], {
    cwd: mobile,
    env: { ...process.env, CI: '1', EXPO_NO_TELEMETRY: '1' },
    maxBuffer: 1 << 26,
    ...options,
  });
// Its Android parts must be those that the installed apps have.
execFileSync(process.execPath, [join(mobile, 'scripts/native.mjs')], { stdio: 'inherit' });

const out = mkdtempSync(join(tmpdir(), 'jarvis-app-'));
try {
  expo(['export', '-p', 'android', '--clear', '--max-workers', '1', '--output-dir', out], { stdio: 'inherit' });
  const config = JSON.parse(expo(['config', '--type', 'public', '--json']).toString('utf8'));
  const { runtimeVersion, version } = config;
  const built = JSON.parse(readFileSync(join(out, 'metadata.json'), 'utf8')).fileMetadata.android;

  const app = join(site, 'app');
  rmSync(app, { recursive: true, force: true });
  mkdirSync(join(app, 'files'), { recursive: true });
  const put = (path, ext) => {
    const from = join(out, path);
    const hash = createHash('sha256').update(readFileSync(from)).digest('base64url');
    // Named by what is in them, so they never change. ".js" lets Cloudflare compress the code.
    const name = `${hash}.${ext}`;
    cpSync(from, join(app, 'files', name));
    return { hash, key: basename(path), url: `/app/files/${name}` };
  };
  const types = { ttf: 'font/ttf', png: 'image/png', jpg: 'image/jpeg', svg: 'image/svg+xml' };
  const launch = { ...put(built.bundle, 'js'), contentType: 'application/javascript' };
  const assets = built.assets.map(({ path, ext }) => ({
    ...put(path, ext),
    contentType: types[ext] ?? 'application/octet-stream',
    fileExtension: `.${ext}`,
  }));
  // A name made from the content: the same app twice is the same update.
  const id = createHash('sha256').update(JSON.stringify([launch, assets, config])).digest('hex');
  const manifest = JSON.stringify({
    id: [id.slice(0, 8), id.slice(8, 12), `4${id.slice(13, 16)}`, `8${id.slice(17, 20)}`, id.slice(20, 32)].join('-'),
    createdAt: new Date().toISOString(),
    runtimeVersion,
    launchAsset: launch,
    assets,
    metadata: {},
    extra: { expoClient: config },
  });
  const signature = sign('sha256', Buffer.from(manifest), key).toString('base64');
  if (!verify('sha256', Buffer.from(manifest), publicKey, Buffer.from(signature, 'base64'))) stop('bad signature');

  const place = join(app, 'android', runtimeVersion);
  mkdirSync(place, { recursive: true });
  writeFileSync(join(place, 'manifest.json'), manifest);
  writeFileSync(join(place, 'signature.txt'), signature);
  // For apps with older Android parts: they show an Update button (features/updates).
  writeFileSync(
    join(app, 'android', 'latest.json'),
    JSON.stringify({
      version,
      runtime: runtimeVersion,
      url: 'https://github.com/ampfibi1/Jarvis/releases/latest/download/JARVIS-Android.apk',
    }),
  );
  console.log(`Update ${version} for runtime ${runtimeVersion}: ${assets.length + 1} files.`);
} finally {
  rmSync(out, { recursive: true, force: true });
}
