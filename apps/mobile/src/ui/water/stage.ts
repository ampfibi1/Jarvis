import { shaking } from './shake';
import { DROPS, Water, type Body, type Rgb, type WaterLook } from './sim';

/** One body of water on the screen: what it is now, and what it turns into. */
export class Stage {
  readonly water = new Water();
  readonly drops = new Float32Array(DROPS * 4);
  readonly stems = new Float32Array(DROPS * 3);
  flow = Math.random() * 40; // no two look alike
  /** The voice, 0..1. */
  level = 0;
  /** Sideways speed-up of the surroundings, such as the browser's window. */
  push = 0;
  /** Changes when something else has to be drawn although nothing moves. */
  version = 0;
  now: WaterLook;
  private heard = 0;
  private jolts = shaking.jolts;

  constructor(
    public target: WaterLook,
    private rest: Body,
  ) {
    this.now = target;
  }

  setLook(look: WaterLook, still: boolean): void {
    this.target = look;
    if (still) this.now = look;
    this.version++;
  }

  setBody(body: Body): void {
    this.rest = body;
    this.version++;
  }

  /** The voice lifts the water. */
  get body(): Body {
    const [x, y, w, h] = this.rest;
    return [x, y, w * (1 + 0.06 * this.heard), h * (1 + 0.16 * this.heard)];
  }

  /** Something splashes into it at `at` (0..1 of the width). */
  hit(at = 0.5, force = 0.9, lean = 0): void {
    this.water.splash(this.body, Math.min(1, Math.max(0, at)), force, lean);
  }

  /** A finger or the mouse goes through it, `by` units further to the right. */
  touch(at: number, by: number): void {
    const moved = Math.max(-1, Math.min(1, by / 24));
    this.water.poke(Math.min(1, Math.max(0, at)), 1.6 * Math.abs(moved));
    if (Math.abs(moved) > 0.8 && this.water.drops.length < 4) this.hit(at, 0.7, moved);
  }

  step(dt: number): void {
    const by = Math.min(1, dt * 5);
    const { now, target } = this;
    if (now !== target) {
      const mix = (a: number, b: number) => a + (b - a) * by;
      const colour = (a: Rgb, b: Rgb): Rgb => [mix(a[0], b[0]), mix(a[1], b[1]), mix(a[2], b[2])];
      this.now = {
        lit: colour(now.lit, target.lit),
        deep: colour(now.deep, target.deep),
        pace: mix(now.pace, target.pace),
        wild: mix(now.wild, target.wild),
        dense: mix(now.dense, target.dense),
      };
    }
    this.flow += this.now.pace * dt;
    // Each louder syllable throws up a small crown.
    if (this.level > this.heard + 0.22 && this.water.drops.length < 6) {
      this.hit(0.25 + 0.5 * Math.random(), 0.5 + 0.6 * this.level);
    }
    this.heard += (this.level - this.heard) * Math.min(1, dt * (this.level > this.heard ? 14 : 5));
    if (this.jolts !== shaking.jolts) {
      this.jolts = shaking.jolts;
      this.hit(0.5 - 0.35 * shaking.side, 1, shaking.side);
    }
    this.water.step(dt, this.body, this.push + shaking.push, this.now.wild);
    this.push = 0;
  }

  get lively(): boolean {
    return this.level > 0.05 || this.now.wild > 0.3 || !this.water.calm;
  }
}
