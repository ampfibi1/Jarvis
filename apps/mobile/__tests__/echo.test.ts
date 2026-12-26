import { isEcho } from '../src/features/voice/echo';
import { sentences } from '../src/features/voice/speaker';
import { isYes } from '../src/features/voice/yes';

it('knows its own voice, also when a word is misheard', () => {
  const said = 'I found three flights. The cheapest one leaves at nine.';
  for (const x of ['I found', 'found three lights the cheapest', 'one leaves at nine', '']) expect(isEcho(x, said)).toBe(true);
  for (const x of ['wait', 'no stop', 'book the second', 'open notepad please']) expect(isEcho(x, said)).toBe(false);
  expect(isEcho('hello', '')).toBe(false);
});

it('cuts a growing text into finished sentences', () => {
  expect(sentences('One. Two! Thr')).toEqual({ ready: 'One. Two!', rest: ' Thr' });
  expect(sentences('It costs 3.5')).toEqual({ ready: '', rest: 'It costs 3.5' });
  expect(sentences('यह नीला है। और')).toEqual({ ready: 'यह नीला है।', rest: ' और' });
});

it('knows a bare yes', () => {
  for (const x of ['Yes', 'ok, do it', 'sí', 'نعم', 'हाँ', 'হ্যাঁ']) expect(isYes(x)).toBe(true);
  for (const x of ['no', 'yes but use Firefox', '']) expect(isYes(x)).toBe(false);
});
