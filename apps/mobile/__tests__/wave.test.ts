import { litPath, loudness, mix, wavePath } from '../src/ui/wave';

it('the wave repeats exactly after one period, so it never jumps', () => {
  const points = wavePath(100, 60, 4, 1.3).slice(1).split('L').slice(0, -2);
  const ys = points.map((p) => p.split(' ')[1]);
  expect(ys.slice(0, 48)).toEqual(ys.slice(48, 96));
  expect(points.at(-1)).toMatch(/^200\.0 /);
  for (const y of ys) expect(Number(y)).toBeGreaterThanOrEqual(-0.1);
});

it('maps the microphone level to the height of the water', () => {
  expect(loudness(undefined)).toBe(0);
  expect(loudness(-160)).toBe(0);
  expect(loudness(-34)).toBeCloseTo(0.5);
  expect(loudness(-3)).toBe(1);
});

it('lights only the rising side of each swell, and repeats with it', () => {
  const parts = litPath(100, 4, 1.3).split('M').slice(1);
  expect(parts.length).toBeGreaterThanOrEqual(2);
  for (const part of parts) {
    const ys = part.split('L').map((p) => Number(p.split(' ')[1]));
    expect([...ys].sort((a, b) => b - a)).toEqual(ys);
  }
});

it('mixes colours', () => {
  expect(mix('#000000', '#ffffff', 0)).toBe('#000000');
  expect(mix('#000000', '#ffffff', 1)).toBe('#ffffff');
  expect(mix('#62d2e8', '#04222c', 0.5)).toBe('#337a8a');
});
