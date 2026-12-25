import { approvalPrompt, spokenReply } from '../src/features/voice/reply';
import { SPOKEN, speechVoice, spokenFor } from '../src/i18n/spoken';
import type { Approval, Task } from '../src/protocol/types';

const task = (over: Partial<Task>): Task => ({
  task_id: 't',
  instruction: 'x',
  source: 'voice',
  state: 'completed',
  created_at: '',
  updated_at: '',
  steps: [],
  message: null,
  question: null,
  origin_device: null,
  ...over,
});

describe('spokenReply', () => {
  it('speaks the result', () => {
    expect(spokenReply(task({ message: 'Opened Notepad.' }))).toBe('Opened Notepad.');
    expect(spokenReply(task({}))).toBe('Done.');
    expect(spokenReply(task({ state: 'failed', message: 'No window.' }))).toMatch(/couldn't finish\. No window/);
    expect(spokenReply(task({ state: 'needs_user_input', question: 'Which file?' }))).toBe('Which file?');
    expect(spokenReply(task({ state: 'cancelled' }))).toBe('Stopped.');
  });
  it('uses the language that was spoken', () => {
    expect(spokenReply(task({}), 'es')).toBe('Listo.');
    expect(spokenReply(task({ state: 'cancelled' }), 'pt-BR')).toBe('Parado.');
    expect(spokenReply(task({ state: 'failed', message: 'Fenster fehlt.' }), 'de')).toBe(
      'Ich konnte es nicht abschließen. Fenster fehlt.',
    );
    expect(spokenFor('zh-Hant-HK').done).toBe('完成了。');
    expect(spokenFor('banglish').done).toBe('Hoyeche.');
    // Languages the phone has no sentences for, and old PCs' "mixed".
    for (const lang of ['xh', 'ta-Latn', 'mixed', '', null]) expect(spokenFor(lang).done).toBe('Done.');
  });
  it('has every sentence in every language', () => {
    for (const row of Object.values(SPOKEN)) {
      expect(Object.values(row).filter((v) => v.trim())).toHaveLength(5);
    }
  });
  it('asks for approval', () => {
    expect(approvalPrompt({ description: 'Press Enter to send.' } as Approval)).toBe(
      'I need your OK on this device: Press Enter to send.',
    );
    expect(approvalPrompt({ description: 'Pulsar Enter' } as Approval, 'es')).toMatch(/^Necesito.*: Pulsar Enter\.$/);
  });
});

describe('speechVoice', () => {
  it.each([
    ['আমি নোটপ্যাড খুলেছি', 'bn', 'bn-BD'],
    ['Opened Notepad.', 'bn', 'en-US'], // English text: not the Bangla voice
    ['Notepad khulechi', 'banglish', 'en-US'],
    ['Notepad खोल दिया', 'hi', 'hi-IN'],
    ['मी नोटपॅड उघडले', 'mr', 'mr-IN'],
    ['He abierto el Bloc de notas.', 'es', 'es-ES'],
    ['He abierto el Bloc de notas.', 'es-MX', 'es-MX'],
    ['The window is not open.', 'es', 'en-US'],
    ['メモ帳を開きました', 'ja', 'ja-JP'],
    ['已打开记事本', 'zh-Hans', 'zh-CN'],
    ['نوٹ پیڈ کھول دیا', 'ur', 'ur-PK'],
    ['Готово', 'mixed', 'ru-RU'],
    ['Ho gaya.', 'hi-Latn', 'en-US'],
    ['Abre', null, 'en-US'],
    ['Notepad oop', 'af', 'af'],
    ['', 'es', 'es-ES'],
    ['Open Notes ユーザー', 'pl', 'ja-JP'], // four of 13 letters, with both ー
    ['Open Notes, メモを', 'pl', 'ja-JP'], // both alphabets together are a quarter
    ['Otvori sada ফাইল', 'hr', 'hr-HR'], // three letters; the vowel sign is none
  ])('%p spoken in %p is read by %p', (text, lang, voice) => {
    expect(speechVoice(text, lang)).toBe(voice);
  });
});
