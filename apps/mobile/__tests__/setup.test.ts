import { friendlyPairError } from '../src/features/pairing/PairForm';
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

describe('friendlyPairError', () => {
  it('points to Tailscale when the PC cannot be reached', () => {
    const r = friendlyPairError(new HttpError(0, 'NETWORK', 'x'));
    expect(r.tailscaleHint).toBe(true);
    expect(r.text).toMatch(/Tailscale/);
  });
  it('explains wrong or expired codes without the Tailscale hint', () => {
    const r = friendlyPairError(new HttpError(401, 'PAIRING_FAILED', 'x'));
    expect(r.tailscaleHint).toBe(false);
    expect(r.text).toMatch(/expired/);
  });
});
