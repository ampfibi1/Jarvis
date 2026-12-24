/**
 * How the water moves. The same small simulation as on the PC (water.py): a surface of
 * points that pull at each other, and threads and drops that leave it and fall back.
 */
export const POINTS = 12; // of the surface, left to right (u_ripple)
export const DROPS = 12; // at the same time (u_drop, u_stem)
const GRAVITY = 330; // units per second, each second

/** Middle x, y and half width, half height. One unit is a point on the screen. */
export type Body = [x: number, y: number, halfWidth: number, halfHeight: number];
export type Rgb = readonly [number, number, number];

export interface WaterLook {
  /** Thin water. */
  lit: Rgb;
  /** Thick water. */
  deep: Rgb;
  /** How fast it flows. */
  pace: number;
  /** 0 still .. 1 splashing. */
  wild: number;
  /** 0 clear .. 1 dark enough to read words on. */
  dense: number;
}

interface Drop {
  x: number;
  y: number;
  vx: number;
  vy: number;
  size: number;
  /** Where the thread comes from that still holds it, and how wide that is. */
  rootX: number;
  rootY: number;
  width: number;
  /** Seconds until the thread breaks. */
  tear: number;
  age: number;
}

export class Water {
  readonly heights = new Float32Array(POINTS); // up is positive, 1 = half the thickness
  private readonly speeds = new Float32Array(POINTS);
  drops: Drop[] = [];

  constructor(private readonly some: () => number = Math.random) {}

  /** Push the surface at `at` (0..1 of the width); the water beside it rises. */
  poke(at: number, force: number): void {
    for (let i = 0; i < POINTS; i++) {
      const d = (i - at * (POINTS - 1)) / 1.3;
      this.speeds[i]! -= force * (1 - d * d) * Math.exp((-d * d) / 2);
    }
  }

  private add(drop: Omit<Drop, 'age'>): void {
    if (this.drops.length < DROPS) this.drops.push({ ...drop, age: 0 });
  }

  /** A small crown: threads of water with a bead at the end. `lean`: to one side. */
  splash(body: Body, at: number, force: number, lean = 0): void {
    const count = 2 + Math.floor(force * 3);
    const x = body[0] + (at * 2 - 1) * body[2] * 0.8;
    const y = body[1] - body[3] * 0.45;
    for (let i = 0; i < count; i++) {
      const side = (i / (count - 1)) * 2 - 1;
      this.add({
        x: x + side * 5,
        y,
        vx: (side * 52 + lean * 90 + (this.some() - 0.5) * 20) * force,
        vy: -185 * (0.55 + 0.45 * this.some()) * force,
        size: 1.6 + this.some() * 2.2,
        rootX: x + side * 7,
        rootY: y,
        width: 2.2 + this.some() * 1.6,
        tear: 0.28 + this.some() * 0.25,
      });
    }
    this.poke(at, force * 2.4);
  }

  /** A drop gathers on the lower side, hangs on a thread and falls. */
  drip(body: Body): void {
    const x = body[0] + (this.some() * 1.5 - 0.75) * body[2];
    const y = body[1] + body[3] * 0.7;
    this.add({
      x,
      y,
      vx: 4 * this.some(),
      vy: 4,
      size: 1.5 + this.some() * 1.6,
      rootX: x,
      rootY: y,
      width: 3,
      tear: 0.3 + this.some() * 0.12,
    });
  }

  /** `push`: sideways speed-up. `wild`: how restless the water is. */
  step(seconds: number, body: Body, push = 0, wild = 0): void {
    const dt = Math.min(seconds, 0.1);
    const { some } = this;
    if (some() < wild * dt * 3) this.poke(some(), (some() - 0.5) * 2.4 * wild);
    if (some() < (wild - 0.2) * dt * 2.2) this.splash(body, 0.12 + 0.76 * some(), 0.45 + 0.6 * wild);
    if (some() < wild * dt * 1.3) this.drip(body);
    if (Math.abs(push) > 12 && some() < dt * 9) {
      const behind = push > 0 ? -1 : 1; // shaken hard, some of it is left behind
      this.splash(body, 0.5 + behind * (0.1 + 0.35 * some()), 0.85, behind);
    }

    const steps = Math.max(1, Math.ceil(dt / 0.012));
    const h = dt / steps;
    const u = this.heights;
    const v = this.speeds;
    for (let n = 0; n < steps; n++) {
      let mean = 0;
      for (let i = 0; i < POINTS; i++) {
        const left = u[Math.max(0, i - 1)]!;
        const right = u[Math.min(POINTS - 1, i + 1)]!;
        const tilt = push * (0.5 - i / (POINTS - 1));
        const pull = 150 * (left + right - 2 * u[i]!) - 6 * u[i]! + tilt;
        v[i] = (v[i]! + pull * h) * (1 - 1.7 * h);
        mean += u[i]! / POINTS;
      }
      for (let i = 0; i < POINTS; i++) {
        u[i] = Math.max(-0.5, Math.min(0.5, u[i]! - mean + v[i]! * h)); // none is lost or added
      }
    }

    this.drops = this.drops.filter((d) => {
      d.age += dt;
      d.vy += GRAVITY * dt;
      d.x += d.vx * dt;
      d.y += d.vy * dt;
      const at = (d.x - body[0]) / body[2];
      const top = body[1] - body[3] * 0.6;
      const back = d.vy > 0 && d.age > d.tear && d.rootY < body[1];
      if (back && Math.abs(at) < 0.9 && d.y > top && d.y < body[1]) {
        this.poke(at / 2 + 0.5, 0.25);
        return false;
      }
      return d.y < body[1] + 120;
    });
  }

  get calm(): boolean {
    return this.drops.length === 0 && this.heights.every((h) => Math.abs(h) < 0.06);
  }

  /** For the shader: where the drops are, and the threads that hold them. */
  spread(drops: Float32Array, stems: Float32Array): void {
    drops.fill(0);
    stems.fill(0);
    this.drops.forEach((d, i) => {
      drops.set([d.x, d.y, d.size], i * 4);
      const whole = 1 - d.age / d.tear;
      if (whole > 0) stems.set([d.rootX, d.rootY, d.width * (0.35 + 0.65 * whole)], i * 3);
    });
  }
}
