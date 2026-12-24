/** How long STOP waits for the socket before also going over HTTP. */
export const STOP_GRACE_MS = 1_500;

/**
 * Delivers an emergency stop by the fastest working route.
 *
 * A socket can look open while it is dead (Wi-Fi to mobile data), or be busy
 * with an earlier command. STOP must not wait for its 20 s timeout: if there is
 * no answer within `graceMs`, HTTP is tried as well and the first success wins.
 * Stopping twice is harmless. Rejects only when both routes failed.
 */
export function fastestStop<S, H>(
  viaSocket: Promise<S>,
  viaHttp: () => Promise<H>,
  graceMs = STOP_GRACE_MS,
): Promise<S | H> {
  return new Promise((resolve, reject) => {
    let http: Promise<H> | null = null;
    let socketFailed = false;
    let httpError: { e: unknown } | null = null;
    const startHttp = () => {
      if (http) return;
      http = viaHttp();
      http.then(resolve, (e: unknown) => {
        httpError = { e };
        if (socketFailed) reject(e);
      });
    };
    const timer = setTimeout(startHttp, graceMs);
    viaSocket.then(
      (v) => {
        clearTimeout(timer);
        resolve(v);
      },
      () => {
        clearTimeout(timer);
        socketFailed = true;
        if (httpError) reject(httpError.e);
        else startHttp();
      },
    );
  });
}
