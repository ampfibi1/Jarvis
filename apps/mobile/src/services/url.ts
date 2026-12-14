/**
 * Validates the PC address typed on the Pair screen.
 *
 * Release builds accept https only (Tailscale serve gives a real certificate).
 * Development builds additionally accept http:// for the Android emulator host
 * (10.0.2.2) and loopback, for testing against a local agent.
 */
const DEV_HTTP_HOSTS = new Set(['10.0.2.2', 'localhost', '127.0.0.1']);

export function normalizeBaseUrl(input: string, allowDevHttp: boolean): string {
  let s = input.trim();
  if (!s) throw new Error('Enter the PC address');
  if (!/^[a-z]+:\/\//i.test(s)) s = `https://${s}`;
  let u: URL;
  try {
    u = new URL(s);
  } catch {
    throw new Error('That is not a valid address');
  }
  const proto = u.protocol.toLowerCase();
  if (proto === 'http:') {
    if (!(allowDevHttp && DEV_HTTP_HOSTS.has(u.hostname))) {
      throw new Error('Use https:// (Tailscale HTTPS). Plain http is not allowed.');
    }
  } else if (proto !== 'https:') {
    throw new Error('Use an https:// address');
  }
  if (u.username || u.password) throw new Error('Do not put a user name or password in the address');
  const port = u.port ? `:${u.port}` : '';
  return `${proto}//${u.hostname}${port}`;
}
