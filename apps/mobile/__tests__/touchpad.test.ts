import {
  SCROLL_PX_PER_NOTCH,
  movePointer,
  screenBounds,
  screenToView,
  scrollNotches,
  viewToScreen,
} from '../src/features/screen/coords';

const shot = { width: 1280, height: 720, origin_x: 0, origin_y: 0, scale: 1280 / 1920 };

describe('touchpad', () => {
  it('bounds of a 1920x1080 monitor', () => {
    expect(screenBounds(shot)).toEqual({ left: 0, top: 0, right: 1919, bottom: 1079 });
  });
  it('moves relative to the pad and clamps to the screen', () => {
    const c = { x: 960, y: 540 };
    const p = movePointer(c, 10, 0, 300, shot);
    expect(p.x).toBeGreaterThan(960);
    expect(p.y).toBe(540);
    expect(movePointer(c, -10000, -10000, 300, shot)).toEqual({ x: 0, y: 0 });
    expect(movePointer(c, 10000, 10000, 300, shot)).toEqual({ x: 1919, y: 1079 });
  });
  it('fast flicks accelerate', () => {
    const slow = movePointer({ x: 0, y: 0 }, 10, 0, 300, shot).x;
    const fast = movePointer({ x: 0, y: 0 }, 20, 0, 300, shot).x;
    expect(fast).toBeGreaterThan(slow * 2);
  });
  it('cursor marker maps back onto the image', () => {
    const layout = { viewWidth: 640, viewHeight: 360 };
    const v = screenToView({ x: 960, y: 540 }, shot, layout)!;
    expect(v.x).toBeCloseTo(320);
    expect(v.y).toBeCloseTo(180);
    expect(viewToScreen(v.x, v.y, shot, layout)).toEqual({ x: 960, y: 540 });
  });
  it('two-finger scroll turns into notches and keeps the remainder', () => {
    expect(scrollNotches(SCROLL_PX_PER_NOTCH * 2 + 5)).toEqual({ notches: 2, rest: 5 });
    expect(scrollNotches(-SCROLL_PX_PER_NOTCH - 1)).toEqual({ notches: -1, rest: -1 });
    expect(scrollNotches(10)).toEqual({ notches: 0, rest: 10 });
    expect(scrollNotches(100000).notches).toBe(20);
  });
});
