/** What the phone feels, for every water on the screen. */
export const shaking = {
  /** Sideways push on the water: a little when tilted, a lot when shaken. */
  push: 0,
  /** Counts hard shakes. */
  jolts: 0,
  /** Which way the last one went: -1 left, 1 right. */
  side: 1,
};

let steady = 0;
let last = 0;

/** `x`: pull along the width of the phone in g, positive when its left side is down. */
export function feel(x: number, now = Date.now()): void {
  steady += (x - steady) * 0.12;
  const sudden = x - steady;
  shaking.push = Math.max(-40, Math.min(40, 5 * steady + 22 * sudden));
  if (Math.abs(sudden) > 0.8 && now - last > 220) {
    last = now;
    shaking.side = sudden > 0 ? -1 : 1;
    shaking.jolts++;
  }
}
