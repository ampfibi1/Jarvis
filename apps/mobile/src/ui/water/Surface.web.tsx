import { useEffect, useRef } from 'react';

import type { Ball } from './ball';
import { painter, type Paint } from './paint';
import type { SurfaceProps } from './Surface';

/**
 * Browsers allow only a few drawing areas with the graphics chip, and pages stay in memory
 * below the one in front. So all water is drawn in one hidden area and copied from there.
 */
interface Shown {
  canvas: HTMLCanvasElement;
  ball: Ball;
  width: number;
  height: number;
  still: boolean;
  onFail: () => void;
  drawn: number;
  last: number;
}
const shown = new Set<Shown>();
let studio: { canvas: HTMLCanvasElement; paint: Paint } | null = null;
let frame = 0;

function open(): typeof studio {
  const canvas = document.createElement('canvas');
  const gl = canvas.getContext('webgl', { antialias: false, powerPreference: 'low-power' });
  if (!gl) throw new Error('no graphics');
  canvas.addEventListener('webglcontextlost', () => {
    studio = null; // the next frame makes a new one
  });
  return { canvas, paint: painter(gl) };
}

function tick(now: number): void {
  frame = requestAnimationFrame(tick);
  if (!studio) {
    try {
      studio = open();
    } catch {
      for (const s of [...shown]) s.onFail();
      return;
    }
  }
  const { canvas, paint } = studio!;
  for (const s of shown) {
    if (s.still ? s.drawn === s.ball.version : now - s.last < (s.ball.lively ? 15 : 30)) continue;
    const box = s.canvas.getBoundingClientRect();
    if (box.width === 0 || box.bottom < 0 || box.top > window.innerHeight) continue;
    if (!s.still) s.ball.step(Math.min(0.1, (now - s.last) / 1000));
    s.last = now;
    s.drawn = s.ball.version;
    const unit = Math.max(2, Math.min(3, window.devicePixelRatio));
    const w = Math.round(s.width * unit);
    const h = Math.round(s.height * unit);
    if (canvas.width < w || canvas.height < h) {
      canvas.width = Math.max(canvas.width, w);
      canvas.height = Math.max(canvas.height, h);
    }
    try {
      paint(s.ball, w, h, unit);
    } catch {
      studio = null;
      for (const each of [...shown]) each.onFail();
      return;
    }
    if (s.canvas.width !== w || s.canvas.height !== h) {
      s.canvas.width = w;
      s.canvas.height = h;
    }
    const pen = s.canvas.getContext('2d');
    pen?.clearRect(0, 0, w, h);
    pen?.drawImage(canvas, 0, canvas.height - h, w, h, 0, 0, w, h);
  }
}

/** Rings run from where the mouse or a finger goes over it. */
function onPointer(e: PointerEvent): void {
  for (const s of shown) {
    if (s.still) continue;
    const box = s.canvas.getBoundingClientRect();
    if (box.width === 0) continue;
    const { x, y, radius } = s.ball;
    const [across, down] = [(e.clientX - box.left - x) / radius, (e.clientY - box.top - y) / radius];
    if (Math.hypot(across, down) < 1) s.ball.brush(across, down);
  }
}

export function Surface({ ball, width, height, still, onFail }: SurfaceProps) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const me: Shown = { canvas: ref.current, ball, width, height, still, onFail, drawn: -1, last: 0 };
    shown.add(me);
    if (shown.size === 1) {
      frame = requestAnimationFrame(tick);
      window.addEventListener('pointermove', onPointer, { passive: true });
    }
    return () => {
      shown.delete(me);
      if (shown.size > 0) return;
      cancelAnimationFrame(frame);
      window.removeEventListener('pointermove', onPointer);
    };
  }, [ball, width, height, still, onFail]);
  return <canvas ref={ref} aria-hidden style={{ position: 'absolute', left: 0, top: 0, width, height, pointerEvents: 'none' }} />;
}
