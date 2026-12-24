import type { StepState, TaskState } from '../../protocol/types';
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
  return d.toLocaleString();
}
