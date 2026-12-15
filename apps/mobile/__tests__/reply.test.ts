import { approvalPrompt, speechLanguage, spokenReply } from '../src/features/voice/reply';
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
  it('asks for approval and picks a voice', () => {
    expect(approvalPrompt({ description: 'press Enter to send.' } as Approval)).toBe(
      'I need your OK on the phone before I press Enter to send.',
    );
    expect(speechLanguage('bn')).toBe('bn-BD');
    expect(speechLanguage('banglish')).toBe('en-US');
  });
});
