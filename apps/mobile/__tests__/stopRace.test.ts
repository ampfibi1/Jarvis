import { fastestStop } from '../src/services/stopRace';

describe('fastestStop', () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it('uses only the socket when it answers quickly', async () => {
    const http = jest.fn(() => Promise.resolve('http'));
    await expect(fastestStop(Promise.resolve('ws'), http)).resolves.toBe('ws');
    jest.advanceTimersByTime(5_000);
    expect(http).not.toHaveBeenCalled();
  });

  it('does not wait for a dead socket', async () => {
    const http = jest.fn(() => Promise.resolve('http'));
    const p = fastestStop(new Promise<string>(() => undefined), http, 1_500);
    jest.advanceTimersByTime(1_400);
    expect(http).not.toHaveBeenCalled();
    jest.advanceTimersByTime(200);
    await expect(p).resolves.toBe('http');
  });

  it('goes to HTTP at once when the socket fails', async () => {
    await expect(fastestStop(Promise.reject(new Error('x')), () => Promise.resolve('http'))).resolves.toBe('http');
  });

  it('reports failure only when both routes failed', async () => {
    await expect(
      fastestStop(Promise.reject(new Error('ws')), () => Promise.reject(new Error('http'))),
    ).rejects.toThrow('http');
  });
});
