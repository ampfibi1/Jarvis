import { execFileSync } from 'node:child_process';
import { join } from 'node:path';

it('says so when a small update would no longer fit the installed app', () => {
  // Fails after a change of the Android parts: then run `node scripts/native.mjs --new`.
  const out = execFileSync(process.execPath, [join(__dirname, '../scripts/native.mjs')], { encoding: 'utf8' });
  expect(out).toMatch(/^The Android parts are those of runtime \d+\.$/m);
});
