import { feel, shaking } from '../src/ui/water/motion';
import { DROPS, Water, type Body, type WaterLook } from '../src/ui/water/sim';
import { Stage } from '../src/ui/water/stage';

const BODY: Body = [100, 40, 80, 20];
const LOOK: WaterLook = { lit: [1, 1, 1], deep: [0, 0, 0.5], pace: 1, wild: 0, dense: 0 };
const highest = (w: Water) => Math.max(...Array.from(w.heights, Math.abs));

/** Always the same "random" numbers. */
function dice(): () => number {
  let n = 7;
  return () => (n = (n * 16807) % 2147483647) / 2147483647;
}

it('splashes, sloshes and comes to rest without losing water', () => {
  const water = new Water(dice());
  water.splash(BODY, 0.3, 0.9);
  expect(water.drops.length).toBeGreaterThan(1);
  let peak = 0;
  for (let i = 0; i < 12; i++) {
    water.step(0.036, BODY);
    peak = Math.max(peak, highest(water));
    expect(Math.abs(water.heights.reduce((a, b) => a + b, 0))).toBeLessThan(0.6);
  }
  expect(peak).toBeGreaterThan(0.02);
  for (let i = 0; i < 300; i++) water.step(0.036, BODY);
  expect(water.calm).toBe(true);
  expect(water.drops).toHaveLength(0);
});

it('leans against a push and never has more drops than the shader takes', () => {
  const water = new Water(dice());
  for (let i = 0; i < 4; i++) water.step(0.036, BODY, 6);
  expect(water.heights[0]).toBeGreaterThan(0);
  expect(water.heights.at(-1)).toBeLessThan(0);
  for (let i = 0; i < 200; i++) {
    water.splash(BODY, 0.5, 1.2);
    water.step(0.036, BODY, 40, 1);
    expect(water.drops.length).toBeLessThanOrEqual(DROPS);
    expect(highest(water)).toBeLessThanOrEqual(0.5);
  }
});

it('feels a tilt as a lean and a shake as a splash', () => {
  for (let i = 0; i < 80; i++) feel(0.5, i * 50);
  expect(shaking.jolts).toBe(0);
  expect(shaking.push).toBeGreaterThan(1);
  const stage = new Stage(LOOK, BODY);
  feel(-1.5, 5000);
  expect(shaking.jolts).toBe(1);
  stage.step(0.03);
  expect(stage.water.drops.length).toBeGreaterThan(0);
});

it('the voice lifts the water and a louder word splashes', () => {
  const stage = new Stage(LOOK, BODY);
  shaking.push = 0;
  stage.step(0.03);
  expect(stage.water.drops).toHaveLength(0);
  stage.level = 0.9;
  stage.step(0.03);
  expect(stage.water.drops.length).toBeGreaterThan(0);
  expect(stage.body[3]).toBeGreaterThan(BODY[3]);
});

it('turns slowly into another colour, or at once when motion is reduced', () => {
  const stage = new Stage(LOOK, BODY);
  const red: WaterLook = { ...LOOK, lit: [1, 0, 0] };
  stage.setLook(red, false);
  stage.step(0.03);
  expect(stage.now.lit[1]).toBeGreaterThan(0.5);
  for (let i = 0; i < 100; i++) stage.step(0.03);
  expect(stage.now.lit[1]).toBeLessThan(0.01);
  stage.setLook(LOOK, true);
  expect(stage.now).toBe(LOOK);
});
