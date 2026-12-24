import { feel, shaking } from './motion';

export { shaking };

const G = 9.81;
/** iPhones count gravity the other way round than Android. */
const SIGN = typeof navigator !== 'undefined' && /iPhone|iPad/.test(navigator.userAgent) ? -1 : 1;
let users = 0;
const onMotion = (e: DeviceMotionEvent) => feel(((e.accelerationIncludingGravity?.x ?? 0) / G) * SIGN);

/** Phones' browsers tell how they are held; some only after a question, which we do not ask. */
export function listenForShaking(): () => void {
  if (++users === 1) window.addEventListener('devicemotion', onMotion);
  return () => {
    if (--users === 0) {
      window.removeEventListener('devicemotion', onMotion);
      feel(0);
    }
  };
}
