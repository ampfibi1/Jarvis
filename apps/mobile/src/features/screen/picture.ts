import type { ScreenshotPayload } from '../../protocol/types';

/** A picture that is shown: a whole one, and on top of it the part that changed since. */
export interface Part {
  uri: string;
  left: number;
  top: number;
  width: number;
  height: number;
}

export type Shot = ScreenshotPayload & { whole?: number; over?: Part | null };

const uri = (p: ScreenshotPayload) => `data:${p.mime};base64,${p.image_base64}`;
export const pictureUri = uri;

/** What the phone has after this answer of the PC. */
export function follow(before: Shot | null, now: ScreenshotPayload): Shot | null {
  if (now.same) return before;
  if (!now.part) return { ...now, whole: now.id, over: null };
  // A part of a picture that is not here: the next answer is a whole one again.
  if (!before || before.whole !== now.part.base) return before;
  const { left, top, width, height } = now.part;
  return { ...before, id: now.id, over: { uri: uri(now), left, top, width, height } };
}

/** Where the whole picture lies in a box of another shape. */
export function fit(box: { w: number; h: number }, shot: { width: number; height: number }) {
  const share = Math.min(box.w / shot.width, box.h / shot.height);
  const [width, height] = [shot.width * share, shot.height * share];
  return { left: (box.w - width) / 2, top: (box.h - height) / 2, width, height };
}
