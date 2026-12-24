import { useEffect, useRef, type RefObject } from 'react';

import type { PictureMouse } from './pictureMouse';

export type { PictureMouse } from './pictureMouse';

export const PICTURE_MOUSE = true;

/** Clicks, right-clicks and the wheel on the picture act at that place on the PC. */
export function usePictureMouse(
  view: RefObject<unknown>,
  active: boolean,
  handlers: PictureMouse,
): void {
  const h = useRef(handlers);
  h.current = handlers;
  useEffect(() => {
    const el = view.current as HTMLElement | null;
    if (!el || !active) return;
    const at = (e: MouseEvent) => {
      const r = el.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top] as const;
    };
    const click = (e: MouseEvent) => h.current.onClick(...at(e), 'left', e.detail > 1);
    const menu = (e: MouseEvent) => {
      e.preventDefault();
      h.current.onClick(...at(e), 'right', false);
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault(); // scroll the PC, not this page
      const unit = e.deltaMode === 1 ? 8 : e.deltaMode === 2 ? 240 : 0.24;
      h.current.onWheel(...at(e), -e.deltaY * unit);
    };
    el.addEventListener('click', click);
    el.addEventListener('contextmenu', menu);
    el.addEventListener('wheel', wheel, { passive: false });
    return () => {
      el.removeEventListener('click', click);
      el.removeEventListener('contextmenu', menu);
      el.removeEventListener('wheel', wheel);
    };
  }, [view, active]);
}
