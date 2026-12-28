import { isSimple, type Simple } from '../src/features/voice/simple';
import { getSimple } from '../src/services/http';

const S: Simple = {
  names: ['facebook', 'youtube', 'visual studio code', 'notepad++', 'ফেসবুক'],
  before: ['open', 'abre'],
  after: ['kholo', 'খোলো'],
  phrases: ['scroll down'],
};

it.each([
  'open facebook',
  'Open Facebook.',
  'open the facebook',
  'facebook kholo',
  'ফেসবুক খোলো।',
  'scroll down',
  'open visual studio code',
  'open notepad++',
  'search cats on youtube',
  'Search for cute cats on YouTube',
])('%s is a whole command', (s) => expect(isSimple(s, S)).toBe(true));

it.each(['open', 'facebook', 'open facebook and', 'open visual', '', 'search cats on', 'search on youtube', 'write to sam on facebook'])(
  '%s is not',
  (s) => expect(isSimple(s, S)).toBe(false),
);

it('an older PC does not know it', () => expect(isSimple('open facebook', null)).toBe(false));

const answers = (status: number, body: unknown) =>
  getSimple({
    baseUrl: 'https://pc',
    fetchImpl: () => Promise.resolve({ ok: status === 200, status, text: async () => JSON.stringify(body) } as Response),
  });
it('asks the PC for the list', async () => {
  expect(await answers(200, S)).toEqual(S);
  expect(await answers(404, {})).toBeNull();
  expect(await answers(200, { names: 'x' })).toBeNull();
  expect(await answers(200, { ...S, names: ['ok', 5] })).toBeNull();
});
