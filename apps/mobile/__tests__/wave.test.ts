import { loudness, waterPath } from '../src/ui/wave';

it('draws a closed body with round ends, inside its own room', () => {
  const points = waterPath([100, 40, 80, 20])
    .slice(1, -1)
    .split('L')
    .map((p) => p.split(' ').map(Number) as [number, number]);
  for (const [x, y] of points) {
    expect(Math.abs(x - 100)).toBeLessThanOrEqual(80);
    expect(Math.abs(y - 40)).toBeLessThanOrEqual(25);
  }
  const tall = (x: number) => {
    const ys = points.filter((p) => Math.abs(p[0] - x) < 0.9).map((p) => p[1]);
    return Math.max(...ys) - Math.min(...ys);
  };
  expect(tall(20)).toBeLessThan(1); // the very end
  expect(tall(30)).toBeGreaterThan(28); // and round right behind it, as on a capsule
  expect(tall(170)).toBeGreaterThan(28);
});

it('maps the microphone level to the height of the water', () => {
  expect(loudness(undefined)).toBe(0);
  expect(loudness(-160)).toBe(0);
  expect(loudness(-34)).toBeCloseTo(0.5);
  expect(loudness(-3)).toBe(1);
});
