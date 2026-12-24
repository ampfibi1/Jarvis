import type { RefObject } from 'react';

export interface PictureMouse {
  onClick: (x: number, y: number, button: 'left' | 'right', repeat: boolean) => void;
  /** Wheel movement in pixels, positive = towards the top of the page. */
  onWheel: (x: number, y: number, dy: number) => void;
}

/** Phones tap the picture; only browsers have a mouse (see pictureMouse.web.ts). */
export const PICTURE_MOUSE = false;

export function usePictureMouse(
  _view: RefObject<unknown>,
  _active: boolean,
  _handlers: PictureMouse,
): void {}
