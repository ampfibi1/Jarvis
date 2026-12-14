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
