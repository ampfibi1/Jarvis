import { Ball, type WaterLook } from '../src/ui/water/ball';

const LOOK: WaterLook = { lit: [1, 1, 1], deep: [0, 0, 0.5], pace: 1, busy: 0, dense: 0 };
const run = (ball: Ball, seconds: number) => {
  for (let i = 0; i < seconds / 0.03; i++) ball.step(0.03);
};

it('vibrates with the voice and comes to rest', () => {
  const ball = new Ball(LOOK, 50, 50, 40);
  run(ball, 0.3);
  expect(ball.voice).toBe(0);
  expect(ball.lively).toBe(false);
  ball.level = 0.8;
  run(ball, 0.3);
  expect(ball.voice).toBeGreaterThan(0.6);
  expect(ball.lively).toBe(true);
  ball.level = 0;
  run(ball, 3);
  expect(ball.lively).toBe(false);
});

it('makes rings where it is touched, and comes to rest', () => {
  const ball = new Ball(LOOK, 50, 50, 40);
  ball.touch(0.8, 0.5, -0.2);
  run(ball, 0.1);
  expect(ball.stir.slice(0, 2)).toEqual([0.5, -0.2]);
  expect(ball.stir[2]).toBeGreaterThan(0.6);
  expect(ball.lively).toBe(true);
  run(ball, 4);
  expect(ball.stir[2]).toBeLessThan(0.01);
  expect(ball.lively).toBe(false);
});

it('is stirred more the longer the mouse goes over it', () => {
  const ball = new Ball(LOOK, 50, 50, 40);
  ball.brush(0, 0);
  const first = ball.stir[2];
  for (let i = 0; i < 9; i++) ball.brush(i / 10, 0);
  expect(ball.stir[2]).toBeGreaterThan(first);
  expect(ball.stir[2]).toBeLessThanOrEqual(1);
});

it('turns slowly into another colour, or at once when motion is reduced', () => {
  const ball = new Ball(LOOK, 50, 50, 40);
  ball.setLook({ ...LOOK, lit: [1, 0, 0] }, false);
  ball.step(0.03);
  expect(ball.now.lit[1]).toBeGreaterThan(0.5);
  run(ball, 3);
  expect(ball.now.lit[1]).toBeLessThan(0.01);
  const before = ball.version;
  ball.setLook(LOOK, true);
  expect(ball.now).toBe(LOOK);
  expect(ball.version).toBeGreaterThan(before);
});
