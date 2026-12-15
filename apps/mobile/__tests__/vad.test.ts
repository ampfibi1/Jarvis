import {
  END_SILENCE_MS,
  MAX_UTTERANCE_MS,
  NO_SPEECH_TIMEOUT_MS,
  SilenceDetector,
  isAlreadyPrepared,
} from '../src/features/voice/vad';

function run(levels: Array<[number, number]>) {
  const d = new SilenceDetector();
  let s = d.state;
  for (const [t, db] of levels) s = d.feed(db, t);
  return s;
}

describe('SilenceDetector', () => {
  it('waits while quiet, then gives up', () => {
    expect(run([[0, -60], [1000, -60]])).toBe('waiting');
    expect(run([[0, -60], [NO_SPEECH_TIMEOUT_MS, -60]])).toBe('no_speech');
  });
  it('ignores a short click', () => {
    expect(run([[0, -60], [100, -20], [150, -60], [300, -60]])).toBe('waiting');
  });
  it('ends after speech then silence', () => {
    const speech: Array<[number, number]> = [];
    for (let t = 0; t <= 1000; t += 100) speech.push([t, -25]);
    expect(run(speech)).toBe('speaking');
    speech.push([1100, -60], [1100 + END_SILENCE_MS - 100, -60]);
    expect(run(speech)).toBe('speaking');
    speech.push([1100 + END_SILENCE_MS, -60]);
    expect(run(speech)).toBe('done');
  });
  it('a pause shorter than the limit does not end it', () => {
    const l: Array<[number, number]> = [[0, -20], [300, -20], [400, -60], [900, -60], [1000, -20], [1500, -20]];
    expect(run(l)).toBe('speaking');
  });
  it('caps the length', () => {
    const l: Array<[number, number]> = [];
    for (let t = 0; t <= MAX_UTTERANCE_MS; t += 500) l.push([t, -20]);
    expect(run(l)).toBe('done');
  });
  it('treats missing metering as silence', () => {
    expect(run([[0, -20], [300, -20], [400, NaN], [400 + END_SILENCE_MS, NaN]])).toBe('done');
  });
});

describe('isAlreadyPrepared', () => {
  it('matches the Android error', () => {
    expect(
      isAlreadyPrepared(
        new Error(
          "Call to function 'AudioRecorder.prepareToRecordAsync' has been rejected. Caused by: AudioRecorder has already been prepared. Stop or release the current session before preparing again.",
        ),
      ),
    ).toBe(true);
    expect(isAlreadyPrepared(new Error('permission denied'))).toBe(false);
  });
});
