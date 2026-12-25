import { loudness } from '../src/ui/wave';

it('maps the microphone level to the height of the water', () => {
  expect(loudness(undefined)).toBe(0);
  expect(loudness(-160)).toBe(0);
  expect(loudness(-34)).toBeCloseTo(0.5);
  expect(loudness(-3)).toBe(1);
});
