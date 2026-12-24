import { decideSubmission } from '../src/features/tasks/submit';
import { isStopCommand, normalizeUtterance } from '../src/features/voice/stopWords';

describe('isStopCommand', () => {
  it.each([
    'stop',
    'Stop',
    'STOP!',
    '  stop.  ',
    'cancel',
    'Cancel please',
    'stop stop',
    'jarvis stop',
    'stop now',
    'থামো',
    'থামো।',
    'থামাও',
    'বন্ধ',
    'বন্ধ করো',
    'সব বন্ধ করো',
    'জারভিস থামো',
    'thamo',
    'Thamo!',
    'bondho koro',
    'bondo',
    'thamao ekhon',
    '¡Para!',
    'detente ahora',
    'Arrête, s’il te plaît',
    'Hör auf!',
    'Стоп!',
    'остановись сейчас',
    'توقف',
    'रुको',
    'बंद करो',
    'ruko abhi',
    '停止。',
    '止めて',
    '멈춰!',
    'หยุด',
    'dừng lại',
    'iptal et',
    'थांबा',
  ])('treats %p as an emergency stop', (s) => {
    expect(isStopCommand(s)).toBe(true);
  });

  it.each([
    '',
    '   ',
    'please',
    'stop the music in spotify',
    'cancel my meeting tomorrow',
    'open chrome and search how to stop procrastinating',
    'chrome bondho koro ar youtube kholo',
    'বন্ধুকে মেসেজ পাঠাও', // "send a message to my friend" – বন্ধু is not বন্ধ
    'stopwatch',
    'thamo na, continue',
    'thamo na', // do not stop
    'seis',
    'acha',
    'para la música en Spotify',
    '停止播放音乐',
    'открой стоп лист',
  ])('does not treat %p as a stop', (s) => {
    expect(isStopCommand(s)).toBe(false);
  });

  it('normalises punctuation including the Bangla danda', () => {
    expect(normalizeUtterance('  থামো।!! ')).toBe('থামো');
  });
});

describe('decideSubmission', () => {
  it('turns a bare stop word into an emergency stop', () => {
    expect(decideSubmission('Stop')).toEqual({ kind: 'stop' });
    expect(decideSubmission('থামো')).toEqual({ kind: 'stop' });
  });
  it('submits normal text as a task (trimmed)', () => {
    expect(decideSubmission('  open notepad ')).toEqual({ kind: 'task', instruction: 'open notepad' });
  });
  it('rejects empty and over-long input', () => {
    expect(decideSubmission('  ')).toEqual({ kind: 'empty' });
    expect(decideSubmission('x'.repeat(2001))).toEqual({ kind: 'too_long', length: 2001 });
  });
});
