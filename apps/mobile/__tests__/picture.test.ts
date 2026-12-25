import { fit, follow, type Shot } from '../src/features/screen/picture';

const whole = (id: number): Shot => ({
  id,
  mime: 'image/jpeg',
  image_base64: `whole${id}`,
  width: 1280,
  height: 720,
  origin_x: 0,
  origin_y: 0,
  scale: 0.5,
  monitor: 0,
});
const part = (id: number, base: number): Shot => ({
  ...whole(id),
  image_base64: `part${id}`,
  part: { base, left: 16, top: 32, width: 64, height: 48 },
});

it('lays a part over the whole picture it belongs to', () => {
  const first = follow(null, whole(1))!;
  const second = follow(first, part(2, 1))!;
  expect(second).toMatchObject({ id: 2, image_base64: 'whole1', over: { left: 16, width: 64 } });
  expect(second.over?.uri).toContain('part2');
  const third = follow(second, part(3, 1))!;
  expect(third.over?.uri).toContain('part3');
  expect(follow(third, whole(4))).toMatchObject({ id: 4, image_base64: 'whole4', over: null });
});

it('keeps what it has when nothing changed, or the part belongs to another picture', () => {
  const first = follow(null, whole(1))!;
  expect(follow(first, { same: true } as Shot)).toBe(first);
  expect(follow(first, part(9, 8))).toBe(first); // it still says 1, so a whole one comes next
  expect(follow(null, part(2, 1))).toBeNull();
});

it('a picture from an older PC has no number', () => {
  const { id: _, ...old } = whole(1);
  expect(follow(null, old)).toMatchObject({ image_base64: 'whole1', over: null });
});

it('fits a wide picture into a high box', () => {
  expect(fit({ w: 400, h: 800 }, { width: 1280, height: 720 })).toEqual({ left: 0, top: 287.5, width: 400, height: 225 });
});
