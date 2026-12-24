import type { StepState, Task, TaskState } from '../../protocol/types';
import type { Tone } from '../../ui/components';
import type { IconName } from '../../ui/Icon';

export const STEP_ICON: Record<StepState, IconName> = {
  pending: 'clock',
  awaiting_approval: 'question',
  running: 'clock',
  succeeded: 'check',
  failed: 'close',
  rejected: 'close',
  skipped: 'pause',
};

export const TASK_STATE_LABEL: Record<TaskState, string> = {
  created: 'Created',
  planning: 'Planning…',
  executing: 'Working…',
  awaiting_approval: 'Waiting for your approval',
  verifying: 'Checking result…',
  paused: 'Paused',
  needs_user_input: 'Needs your answer',
  completed: 'Done',
  failed: 'Failed',
  cancelled: 'Cancelled',
  connection_lost: 'Connection lost',
};

export const TASK_TONE: Record<TaskState, Tone> = {
  created: 'busy',
  planning: 'busy',
  executing: 'busy',
  awaiting_approval: 'warn',
  verifying: 'busy',
  paused: 'warn',
  needs_user_input: 'warn',
  completed: 'ok',
  failed: 'bad',
  cancelled: 'neutral',
  connection_lost: 'warn',
};

export function canPause(s: TaskState) {
  return s === 'planning' || s === 'executing' || s === 'verifying' || s === 'awaiting_approval';
}
export function canResume(s: TaskState) {
  return s === 'paused' || s === 'connection_lost';
}
export function canCancel(s: TaskState) {
  return s !== 'completed' && s !== 'failed' && s !== 'cancelled';
}

export function formatTime(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString([], { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function formatClock(iso: string | null): string {
  const d = new Date(iso ?? '');
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

/** Today, Yesterday, then the date; the order of the tasks stays. */
export function groupByDay(tasks: Task[], now = new Date()): Array<{ title: string; data: Task[] }> {
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const groups: Array<{ title: string; data: Task[] }> = [];
  for (const t of tasks) {
    const d = new Date(t.created_at);
    const day = d.toDateString();
    const title =
      day === now.toDateString()
        ? 'Today'
        : day === yesterday.toDateString()
          ? 'Yesterday'
          : Number.isNaN(d.getTime())
            ? 'Earlier'
            : d.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' });
    const last = groups[groups.length - 1];
    if (last?.title === title) last.data.push(t);
    else groups.push({ title, data: [t] });
  }
  return groups;
}
