import { containRect, screenCenter, viewToScreen } from '../src/features/screen/coords';

// 2560x1440 monitor downscaled to 1280x720 => scale 0.5
const shot = { width: 1280, height: 720, origin_x: 0, origin_y: 0, scale: 0.5 };

describe('viewToScreen', () => {
  it('maps a tap in an exactly-sized view (no letterbox)', () => {
    // View shows the image at 640x360 (k = 0.5)
    const layout = { viewWidth: 640, viewHeight: 360 };
    // tap (320,180) -> image (640,360) -> screen (1280,720)
    expect(viewToScreen(320, 180, shot, layout)).toEqual({ x: 1280, y: 720 });
    expect(viewToScreen(0, 0, shot, layout)).toEqual({ x: 0, y: 0 });
  });

  it('adds the monitor origin (secondary monitor left of primary)', () => {
    const s2 = { ...shot, origin_x: -2560, origin_y: 100 };
    const layout = { viewWidth: 1280, viewHeight: 720 }; // k = 1
    expect(viewToScreen(100, 50, s2, layout)).toEqual({ x: -2560 + 200, y: 100 + 100 });
  });

  it('handles scale = 1 (no downscale)', () => {
    const s3 = { width: 1280, height: 1024, origin_x: 1920, origin_y: 0, scale: 1 };
    const layout = { viewWidth: 320, viewHeight: 256 }; // k = 0.25
    expect(viewToScreen(160, 128, s3, layout)).toEqual({ x: 1920 + 640, y: 512 });
  });

  it('accounts for letterboxing with resizeMode=contain', () => {
    // A tall view: image 1280x720 drawn at 400x225, centred vertically (offsetY = 87.5)
    const layout = { viewWidth: 400, viewHeight: 400 };
    const r = containRect(shot, layout);
    expect(r.offsetX).toBeCloseTo(0);
    expect(r.offsetY).toBeCloseTo(87.5);
    // tap in the top letterbox -> null
    expect(viewToScreen(200, 50, shot, layout)).toBeNull();
    // centre of the image -> centre of the screen
    expect(viewToScreen(200, 200, shot, layout)).toEqual({ x: 1280, y: 720 });
  });

  it('clamps the far edge onto the monitor', () => {
    const layout = { viewWidth: 640, viewHeight: 360 };
    expect(viewToScreen(640, 360, shot, layout)).toEqual({ x: 2558, y: 1438 });
  });

  it('rejects degenerate inputs', () => {
    expect(viewToScreen(1, 1, { ...shot, scale: 0 }, { viewWidth: 10, viewHeight: 10 })).toBeNull();
    expect(viewToScreen(1, 1, shot, { viewWidth: 0, viewHeight: 0 })).toBeNull();
  });
});

describe('screenCenter', () => {
  it('is the centre of the captured monitor in screen coordinates', () => {
    expect(screenCenter({ ...shot, origin_x: 1920 })).toEqual({ x: 1920 + 1280, y: 720 });
  });
});
