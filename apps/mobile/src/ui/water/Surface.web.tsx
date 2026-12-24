import { useEffect, useRef } from 'react';

import { painter, type Paint } from './paint';
import type { Stage } from './stage';
import type { SurfaceProps } from './Surface';

/**
 * Browsers allow only a few drawing areas with the graphics chip, and pages stay in memory
 * below the one in front. So all water is drawn in one hidden area and copied from there.
 */
interface Shown {
  canvas: HTMLCanvasElement;
  stage: Stage;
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
let windowX = 0;
let windowSpeed = 0;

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
    if (s.still ? s.drawn === s.stage.version : now - s.last < (s.stage.lively ? 15 : 30)) continue;
    const box = s.canvas.getBoundingClientRect();
    if (box.width === 0 || box.bottom < 0 || box.top > window.innerHeight) continue;
    const dt = Math.min(0.1, (now - s.last) / 1000);
    if (!s.still) {
      // Water stays behind when the browser's window is dragged.
      const speed = (window.screenX - windowX) / Math.max(dt, 0.001);
      s.stage.push = Math.max(-40, Math.min(40, (speed - windowSpeed) / 14));
      s.stage.step(dt);
    }
    s.last = now;
    s.drawn = s.stage.version;
    const unit = Math.max(2, Math.min(3, window.devicePixelRatio));
    const w = Math.round(s.width * unit);
    const h = Math.round(s.height * unit);
    if (canvas.width < w || canvas.height < h) {
      canvas.width = Math.max(canvas.width, w);
      canvas.height = Math.max(canvas.height, h);
    }
    paint(s.stage, w, h, unit);
    if (s.canvas.width !== w || s.canvas.height !== h) {
      s.canvas.width = w;
      s.canvas.height = h;
    }
    const pen = s.canvas.getContext('2d');
    pen?.clearRect(0, 0, w, h);
    pen?.drawImage(canvas, 0, canvas.height - h, w, h, 0, 0, w, h);
  }
  followWindow(now);
}

let windowAt = 0;
function followWindow(now: number): void {
  const dt = (now - windowAt) / 1000;
  if (dt < 0.03) return;
  windowSpeed = (window.screenX - windowX) / dt;
  windowX = window.screenX;
  windowAt = now;
}

/** The water parts where the mouse or a finger goes through it. */
function onPointer(e: PointerEvent): void {
  for (const s of shown) {
    if (s.still) continue;
    const box = s.canvas.getBoundingClientRect();
    if (box.width === 0) continue;
    const [x, y, halfWidth, halfHeight] = s.stage.body;
    const at = (e.clientX - box.left - x) / halfWidth;
    if (Math.abs(at) <= 1 && Math.abs(e.clientY - box.top - y) <= halfHeight * 1.2) {
      s.stage.touch(at / 2 + 0.5, e.movementX);
    }
  }
}

export function Surface({ stage, width, height, still, onFail }: SurfaceProps) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const me: Shown = { canvas: ref.current, stage, width, height, still, onFail, drawn: -1, last: 0 };
    shown.add(me);
    if (shown.size === 1) {
      windowX = window.screenX;
      frame = requestAnimationFrame(tick);
      window.addEventListener('pointermove', onPointer, { passive: true });
    }
    return () => {
      shown.delete(me);
      if (shown.size > 0) return;
      cancelAnimationFrame(frame);
      window.removeEventListener('pointermove', onPointer);
    };
  }, [stage, width, height, still, onFail]);
  return <canvas ref={ref} aria-hidden style={{ position: 'absolute', left: 0, top: 0, width, height, pointerEvents: 'none' }} />;
}
