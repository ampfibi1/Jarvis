import type { Approval, Language, Task } from '../../protocol/types';
import { said } from '../../i18n/language';
import { spokenFor } from '../../i18n/spoken';

/** What JARVIS says out loud when a task ends, in the user's language (pure, tested). */
export function spokenReply(task: Task, lang: Language | null = null): string {
  const say = spokenFor(lang);
  const msg = said((task.message ?? '').trim());
  switch (task.state) {
    case 'completed':
      return msg || say.done;
    case 'failed':
      return msg ? `${say.failed} ${msg}` : say.failed;
    case 'cancelled':
      return say.stopped;
    case 'needs_user_input':
      return (task.question ?? msg) || say.needInfo;
    default:
      return msg;
  }
}

export function approvalPrompt(a: Approval, lang: Language | null = null): string {
  return `${spokenFor(lang).needOk} ${said(a.description).replace(/[.。।]$/, '')}.`;
}
