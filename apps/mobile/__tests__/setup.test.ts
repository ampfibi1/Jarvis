import { explain } from '../src/features/pairing/usePair';
import { checkReachable, HttpError } from '../src/services/http';

const ok = (status = 200) =>
  jest.fn(async () => ({ ok: status < 300, status, json: async () => ({ ok: true }) }) as unknown as Response);

describe('checkReachable', () => {
  it('is true when the PC answers healthz', async () => {
    const f = ok();
    await expect(checkReachable('https://pc.tail1.ts.net', f)).resolves.toBe(true);
    expect(f).toHaveBeenCalledWith('https://pc.tail1.ts.net/v1/healthz', expect.anything());
  });
  it('is false on network errors and bad statuses', async () => {
    const boom = jest.fn(async () => {
      throw new TypeError('Network request failed');
    });
    await expect(checkReachable('https://pc.tail1.ts.net', boom)).resolves.toBe(false);
    await expect(checkReachable('https://pc.tail1.ts.net', ok(502))).resolves.toBe(false);
  });
});

describe('what to do when pairing fails', () => {
  it('says what to check when the PC cannot be reached', () => {
    expect(explain(new HttpError(0, 'NETWORK', 'x'))).toMatch(/same Wi-Fi/);
    expect(explain(new HttpError(0, 'NETWORK', 'x'))).not.toMatch(/Tailscale/);
  });
  it('explains wrong or expired codes', () => {
    expect(explain(new HttpError(401, 'PAIRING_FAILED', 'x'))).toMatch(/New code/);
  });
});
