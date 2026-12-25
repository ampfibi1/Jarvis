import { act } from 'react';
import { createRoot } from 'test-renderer';

import { PcPicture } from '../src/features/screen/PcPicture';
import type { Shot } from '../src/features/screen/picture';

const shot = (n: number, over?: number): Shot => ({
  id: n,
  mime: 'image/jpeg',
  image_base64: `whole${over ? 1 : n}`,
  width: 1280,
  height: 720,
  origin_x: 0,
  origin_y: 0,
  scale: 1,
  monitor: 0,
  whole: over ? 1 : n,
  over: over ? { uri: `over${over}`, left: 0, top: 0, width: 16, height: 16 } : null,
});

let root: ReturnType<typeof createRoot>;
const images = () => root.container.queryAll((n) => typeof n.props.source?.uri === 'string');
const uri = (n: { props: Record<string, unknown> }) => (n.props.source as { uri: string }).uri;
const names = () => images().map((i) => uri(i).split(',').pop());
const show = (s: Shot) => act(async () => root.render(<PcPicture shot={s} />));
const loaded = (name: string, how: 'onLoad' | 'onError' = 'onLoad') =>
  act(async () => images().find((i) => uri(i).endsWith(name))!.props[how]());

beforeEach(async () => {
  root = createRoot();
  await show(shot(1));
  const box = root.container.queryAll((n) => typeof n.props.onLayout === 'function')[0]!;
  await act(async () => box.props.onLayout({ nativeEvent: { layout: { width: 320, height: 180 } } }));
});
afterEach(() => act(async () => root.unmount()));

it('a slow phone finishes one picture before it takes the newest', async () => {
  await show(shot(2));
  await show(shot(3));
  await show(shot(4));
  expect(names()).toEqual(['whole1', 'whole2']); // 3 and 4 do not push it out
  await loaded('whole2');
  expect(names()).toEqual(['whole2', 'whole4']);
  await loaded('whole4');
  expect(names()).toEqual(['whole4']);
});

it('shows a whole picture and its part only when both are unpacked', async () => {
  await show({ ...shot(6, 6), image_base64: 'whole5', whole: 5 });
  await loaded('over6');
  expect(names()).toContain('whole1');
  await loaded('whole5');
  expect(names()).toEqual(['whole5', 'over6']);
});

it('a picture that cannot be unpacked does not hold up the next one', async () => {
  await show(shot(2));
  await show(shot(3));
  await loaded('whole2', 'onError');
  expect(names()).toContain('whole3');
});
