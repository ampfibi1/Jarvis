import type { ScreenshotPayload } from '../../protocol/types';

export type ShotGeometry = Pick<
  ScreenshotPayload,
  'width' | 'height' | 'origin_x' | 'origin_y' | 'scale'
>;

export interface Layout {
  /** Size of the <Image> view on the phone, in dp. */
  viewWidth: number;
  viewHeight: number;
}

/** Where the bitmap is actually drawn inside the view with resizeMode="contain". */
export function containRect(shot: Pick<ShotGeometry, 'width' | 'height'>, layout: Layout) {
  const k = Math.min(layout.viewWidth / shot.width, layout.viewHeight / shot.height);
  const drawnW = shot.width * k;
  const drawnH = shot.height * k;
  return {
    k,
    offsetX: (layout.viewWidth - drawnW) / 2,
    offsetY: (layout.viewHeight - drawnH) / 2,
    drawnW,
    drawnH,
  };
}

/**
 * Converts a tap at (tapX, tapY) in view coordinates to a desktop screen point.
 *
 *   imagePx = (tap - letterbox offset) / (displayed size / image size)
 *   screen  = origin + imagePx / scale        (scale from the screenshot event)
 *
 * Returns null when the tap lands in the letterbox outside the image.
 */
export function viewToScreen(
  tapX: number,
  tapY: number,
  shot: ShotGeometry,
  layout: Layout,
): { x: number; y: number } | null {
  if (shot.width <= 0 || shot.height <= 0 || shot.scale <= 0) return null;
  if (layout.viewWidth <= 0 || layout.viewHeight <= 0) return null;
  const r = containRect(shot, layout);
  const ix = (tapX - r.offsetX) / r.k;
  const iy = (tapY - r.offsetY) / r.k;
  if (ix < 0 || iy < 0 || ix > shot.width || iy > shot.height) return null;
  // Clamp to the last pixel so a tap on the far edge stays on this monitor.
  const cx = Math.min(ix, shot.width - 1);
  const cy = Math.min(iy, shot.height - 1);
  return {
    x: Math.round(shot.origin_x + cx / shot.scale),
    y: Math.round(shot.origin_y + cy / shot.scale),
  };
}

/** Centre of the captured monitor in screen coordinates (used for scroll). */
export function screenCenter(shot: ShotGeometry): { x: number; y: number } {
  return {
    x: Math.round(shot.origin_x + shot.width / shot.scale / 2),
    y: Math.round(shot.origin_y + shot.height / shot.scale / 2),
  };
}

/** Screen bounds of the captured monitor, in screen pixels. */
export function screenBounds(shot: ShotGeometry) {
  return {
    left: shot.origin_x,
    top: shot.origin_y,
    right: Math.round(shot.origin_x + shot.width / shot.scale) - 1,
    bottom: Math.round(shot.origin_y + shot.height / shot.scale) - 1,
  };
}

/**
 * Touchpad movement → new cursor position, like a laptop touchpad:
 * dragging across the full pad width moves about `sensitivity` monitor widths
 * at normal speed, with a little acceleration for fast flicks.
 */
export function movePointer(
  cursor: { x: number; y: number },
  dx: number,
  dy: number,
  padWidth: number,
  shot: ShotGeometry,
  sensitivity = 1.2,
): { x: number; y: number } {
  const b = screenBounds(shot);
  const monitorW = b.right - b.left + 1;
  const base = (monitorW / Math.max(1, padWidth)) * sensitivity;
  const speed = Math.hypot(dx, dy);
  const accel = speed > 12 ? 1.6 : 1;
  const x = Math.round(cursor.x + dx * base * accel);
  const y = Math.round(cursor.y + dy * base * accel);
  return {
    x: Math.min(b.right, Math.max(b.left, x)),
    y: Math.min(b.bottom, Math.max(b.top, y)),
  };
}

/** Where to draw the cursor marker on the image view (inverse of viewToScreen). */
export function screenToView(
  pt: { x: number; y: number },
  shot: ShotGeometry,
  layout: Layout,
): { x: number; y: number } | null {
  if (shot.scale <= 0 || layout.viewWidth <= 0 || layout.viewHeight <= 0) return null;
  const r = containRect(shot, layout);
  return {
    x: r.offsetX + (pt.x - shot.origin_x) * shot.scale * r.k,
    y: r.offsetY + (pt.y - shot.origin_y) * shot.scale * r.k,
  };
}

/** Two-finger vertical drag → wheel notches (positive = up), keeping the remainder. */
export const SCROLL_PX_PER_NOTCH = 24;
export function scrollNotches(accumDy: number): { notches: number; rest: number } {
  // Natural scrolling: fingers moving down scroll the page up.
  const n = Math.trunc(accumDy / SCROLL_PX_PER_NOTCH);
  const notches = Math.max(-20, Math.min(20, n));
  return { notches, rest: accumDy - notches * SCROLL_PX_PER_NOTCH };
}
