// An update must fit the Android parts of the installed app: its code calls them by name.
// This notes which parts there are. When one changes, the test __tests__/native.test.ts
// fails until somebody raises the number:
//
//   node scripts/native.mjs --new    the parts changed: people install the next version
//
// Apps with the old number then get the Update button instead of a small update.
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const root = new URL('../', import.meta.url);
const file = new URL('native.json', root);
// React Native keeps its own Android parts elsewhere; the other one runs the app's code.
const ENGINE = ['node_modules/react-native', 'node_modules/hermes-compiler'];
const read = (name) => JSON.parse(readFileSync(new URL(name, root), 'utf8'));

export function parts() {
  const { version, android, ...app } = read('app.json').expo;
  const { versionCode, ...rest } = android;
  delete app.web; // only the browser version
  const libraries = Object.entries(read('package-lock.json').packages)
    .filter(([path]) => ENGINE.includes(path) || (path && existsSync(new URL(`${path}/android`, root))))
    .map(([path, { version: v }]) => `${path}@${v}`)
    .sort();
  if (libraries.length < 10) throw new Error('run npm ci first');
  return createHash('sha256').update(JSON.stringify([app, rest, libraries])).digest('hex');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const now = existsSync(file) ? read('native.json') : { runtime: '0', parts: '' };
  const found = parts();
  if (now.parts === found) {
    console.log(`The Android parts are those of runtime ${now.runtime}.`);
  } else if (process.argv.includes('--new')) {
    const runtime = String(Number(now.runtime) + 1);
    writeFileSync(file, `${JSON.stringify({ runtime, parts: found }, null, 2)}\n`);
    console.log(`Runtime ${runtime}: publish the next version with an APK.`);
  } else {
    console.error('The Android parts changed. See scripts/native.mjs.');
    process.exit(1);
  }
}
