import { listRoutines } from '../src/services/http';
import { initialState, reducer } from '../src/state/reducer';
import { ev } from './helpers/fixtures';

const ROUTINE = { routine_id: 1, name: 'Tea', request: 'order tea', steps: ['Open the shop'] };
const answer = (status: number, body: unknown) => () =>
  Promise.resolve({ ok: status === 200, status, json: () => Promise.resolve(body) } as Response);

it('keeps the list the PC sends', () => {
  const s = reducer(initialState, { kind: 'event', event: ev('routines_changed', { routines: [ROUTINE] }) });
  expect(s.routines).toEqual([ROUTINE]);
  expect(reducer(s, { kind: 'routines_loaded', routines: [] }).routines).toEqual([]);
});

it('reads the list, and finds none on a PC that does not know routines', async () => {
  const opts = { baseUrl: 'https://pc.example', authorization: 'Bearer x' };
  expect(await listRoutines({ ...opts, fetchImpl: answer(200, { routines: [ROUTINE] }) })).toEqual([ROUTINE]);
  expect(await listRoutines({ ...opts, fetchImpl: answer(404, {}) })).toEqual([]);
  await expect(listRoutines({ ...opts, fetchImpl: answer(500, {}) })).rejects.toThrow('HTTP 500');
});
