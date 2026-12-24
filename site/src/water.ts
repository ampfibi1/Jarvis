/**
 * The water of JARVIS for this page: the same shader and movement as in the app
 * (apps/mobile/src/ui/water). Built by `npm run site:water` in relay/ into ../water.js.
 */
import { painter, type Paint } from '../../apps/mobile/src/ui/water/paint';
import type { WaterLook } from '../../apps/mobile/src/ui/water/sim';
import { Stage } from '../../apps/mobile/src/ui/water/stage';

type Rgb = [number, number, number];
const c = (r: number, g: number, b: number): Rgb => [r / 255, g / 255, b / 255];
const COLOURS = {
  blue: { lit: c(143, 208, 238), deep: c(11, 63, 115) },
  green: { lit: c(143, 240, 192), deep: c(10, 90, 60) },
  amber: { lit: c(255, 213, 138), deep: c(122, 67, 0) },
  red: { lit: c(255, 138, 146), deep: c(176, 12, 34) },
};
interface Look {
  colour: keyof typeof COLOURS;
  pace?: number;
  wild?: number;
  dense?: number;
}
const full = ({ colour, pace = 0.7, wild = 0.1, dense = 0.9 }: Look): WaterLook => ({
  ...COLOURS[colour],
  pace,
  wild,
  dense,
});

const still = matchMedia('(prefers-reduced-motion: reduce)');
const all = new Set<Pool>();
let studio: { canvas: HTMLCanvasElement; paint: Paint } | null = null;
let failed = false;

/** Water behind the content of `box`, which must be positioned and must not clip. */
class Pool {
  readonly stage: Stage;
  readonly canvas = document.createElement('canvas');
  width = 0;
  height = 0;
  last = 0;
  drawn = -1;

  constructor(
    readonly box: HTMLElement,
    look: Look,
    private readonly spill = 18,
  ) {
    this.stage = new Stage(full(look), [0, 0, 1, 1]);
    this.canvas.setAttribute('aria-hidden', 'true');
    this.canvas.style.cssText = `position:absolute;pointer-events:none;z-index:0;left:${-spill}px;top:${-spill}px`;
    box.prepend(this.canvas);
    new ResizeObserver(() => this.fit()).observe(box);
    this.fit();
    all.add(this);
    if (failed) box.classList.add('no-water');
  }

  private fit(): void {
    const { offsetWidth: w, offsetHeight: h } = this.box;
    if (!w || !h) return;
    this.width = w + 2 * this.spill;
    this.height = h + 2.5 * this.spill;
    this.canvas.style.width = `${this.width}px`;
    this.canvas.style.height = `${this.height}px`;
    this.stage.setBody([this.width / 2, this.spill + h / 2, (w / 2) * 0.98, (h / 2) * 0.9]);
  }

  look(look: Look): void {
    this.stage.setLook(full(look), still.matches);
  }

  hit(at?: number, force?: number): void {
    if (!still.matches) this.stage.hit(at, force);
  }

  set level(value: number) {
    this.stage.level = still.matches ? 0 : value;
  }
}

function tick(now: number): void {
  requestAnimationFrame(tick);
  if (failed || !all.size) return;
  if (!studio) {
    try {
      const canvas = document.createElement('canvas');
      const gl = canvas.getContext('webgl', { antialias: false, powerPreference: 'low-power' });
      if (!gl) throw new Error('no graphics');
      canvas.addEventListener('webglcontextlost', () => (studio = null));
      studio = { canvas, paint: painter(gl) };
    } catch {
      failed = true;
      for (const p of all) p.box.classList.add('no-water');
      return;
    }
  }
  const { canvas, paint } = studio;
  for (const p of all) {
    if (!p.width) continue;
    if (still.matches ? p.drawn === p.stage.version : now - p.last < (p.stage.lively ? 15 : 30)) continue;
    const at = p.canvas.getBoundingClientRect();
    if (!at.width || at.bottom < 0 || at.top > innerHeight) continue;
    if (!still.matches) p.stage.step(Math.min(0.1, (now - p.last) / 1000));
    p.last = now;
    p.drawn = p.stage.version;
    const unit = Math.min(2, Math.max(1.5, devicePixelRatio));
    const w = Math.round(p.width * unit);
    const h = Math.round(p.height * unit);
    if (canvas.width < w || canvas.height < h) {
      canvas.width = Math.max(canvas.width, w);
      canvas.height = Math.max(canvas.height, h);
    }
    paint(p.stage, w, h, unit);
    if (p.canvas.width !== w || p.canvas.height !== h) {
      p.canvas.width = w;
      p.canvas.height = h;
    }
    const pen = p.canvas.getContext('2d');
    pen?.clearRect(0, 0, w, h);
    pen?.drawImage(canvas, 0, canvas.height - h, w, h, 0, 0, w, h);
  }
}
requestAnimationFrame(tick);

/** The water parts where the mouse or a finger goes through it. */
addEventListener(
  'pointermove',
  (e) => {
    if (still.matches) return;
    for (const p of all) {
      const at = p.canvas.getBoundingClientRect();
      const [x, y, halfWidth, halfHeight] = p.stage.body;
      const along = (e.clientX - at.left - x) / halfWidth;
      if (Math.abs(along) <= 1 && Math.abs(e.clientY - at.top - y) <= halfHeight * 1.2) {
        p.stage.touch(along / 2 + 0.5, e.movementX);
      }
    }
  },
  { passive: true },
);

export const water = (box: HTMLElement, look: Look, spill?: number): Pool => new Pool(box, look, spill);
