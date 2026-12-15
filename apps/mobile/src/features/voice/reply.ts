import type { Approval, Language, Task } from '../../protocol/types';

/** What JARVIS says out loud when a task ends (pure, tested). */
export function spokenReply(task: Task): string {
  const msg = (task.message ?? '').trim();
  switch (task.state) {
    case 'completed':
      return msg || 'Done.';
    case 'failed':
      return msg ? `I couldn't finish. ${msg}` : "Sorry, I couldn't finish that.";
    case 'cancelled':
      return 'Stopped.';
    case 'needs_user_input':
      return (task.question ?? msg) || 'I need more information.';
    default:
      return msg;
  }
}

export function approvalPrompt(a: Approval): string {
  return `I need your OK on the phone before I ${a.description.replace(/\.$/, '')}.`;
}

/** Text-to-speech language for the user's language (Bangla voice if installed). */
export function speechLanguage(lang: Language | null): string {
  return lang === 'bn' ? 'bn-BD' : 'en-US';
}
