export type Rgb = [number, number, number];

export interface WaterLook {
  /** Thin water. */
  lit: Rgb;
  /** Thick water. */
  deep: Rgb;
  /** How fast it flows. */
  pace: number;
  /** 0 calm .. 1 slow waves run around it. */
  busy: number;
  /** 0 clear .. 1 dark enough in the middle for a sign. */
  dense: number;
}

/** One ball of water on the screen: what it is now, and what it turns into. */
export class Ball {
  flow = Math.random() * 40; // no two look alike
  clock = 5;
  /** The voice, 0..1; makes it vibrate. */
  level = 0;
  /** How strongly it vibrates now. */
  voice = 0;
  /** Changes when something else has to be drawn although nothing moves. */
  version = 0;
  now: WaterLook;
  /** Where a finger or the mouse stirs it (in radii from its middle), and how much, 0..1. */
  readonly stir: [number, number, number] = [0, 0, 0];

  constructor(
    public target: WaterLook,
    public x: number,
    public y: number,
    public radius: number,
  ) {
    this.now = target;
  }

  setLook(look: WaterLook, still: boolean): void {
    this.target = look;
    if (still) this.now = look;
    this.version++;
  }

  place(x: number, y: number, radius: number): void {
    [this.x, this.y, this.radius] = [x, y, radius];
    this.version++;
  }

  /** A finger or the mouse touches it here; rings run from there. */
  touch(force = 0.8, x = 0, y = 0): void {
    this.stir[0] = x;
    this.stir[1] = y;
    this.stir[2] = Math.min(1, Math.max(this.stir[2], force));
  }

  /** The mouse goes over it. */
  brush(x: number, y: number): void {
    this.touch(Math.min(0.9, this.stir[2] + 0.15), x, y);
  }

  step(dt: number): void {
    const { now, target } = this;
    if (now !== target) {
      const by = Math.min(1, dt * 5);
      const mix = (a: number, b: number) => a + (b - a) * by;
      const colour = (a: Rgb, b: Rgb): Rgb => [mix(a[0], b[0]), mix(a[1], b[1]), mix(a[2], b[2])];
      this.now = {
        lit: colour(now.lit, target.lit),
        deep: colour(now.deep, target.deep),
        pace: mix(now.pace, target.pace),
        busy: mix(now.busy, target.busy),
        dense: mix(now.dense, target.dense),
      };
    }
    this.flow += this.now.pace * dt;
    this.clock += dt;
    this.stir[2] *= Math.exp(-1.8 * dt);
    const to = this.level;
    this.voice += (to - this.voice) * Math.min(1, dt * (to > this.voice ? 14 : 5));
  }

  /** It moves so fast that it needs every picture. */
  get lively(): boolean {
    return this.voice > 0.04 || this.stir[2] > 0.04 || this.now.busy > 0.3;
  }
}
