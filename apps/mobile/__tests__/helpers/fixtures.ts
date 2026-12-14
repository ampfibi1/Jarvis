import type { AgentEvent, Approval, EventPayloads, EventType, Step, Task } from '../../src/protocol/types';

export const BOOT = '11111111-1111-4111-8111-111111111111';
export const TASK_ID = '22222222-2222-4222-8222-222222222222';

let seq = 0;
export function resetSeq(n = 0) {
  seq = n;
}

export function ev<T extends EventType>(
  type: T,
  payload: EventPayloads[T],
  extra: Partial<{ request_id: string | null; task_id: string | null; seq: number; boot_id: string }> = {},
): AgentEvent {
  seq += 1;
  return {
    protocol: 1,
    event_id: `00000000-0000-4000-8000-${String(seq).padStart(12, '0')}`,
    seq: extra.seq ?? seq,
    boot_id: extra.boot_id ?? BOOT,
    ts: '2026-12-14T19:00:00Z',
    type,
    request_id: extra.request_id ?? null,
    task_id: extra.task_id ?? null,
    payload,
  } as AgentEvent;
}

export function step(i: number, state: Step['state'] = 'pending'): Step {
  return {
    step_id: `step-${i}`,
    index: i,
    description: `step ${i}`,
    tool: 'open_application',
    args_preview: { app: 'chrome' },
    state,
    error_code: null,
    started_at: null,
    finished_at: null,
  };
}

export function task(over: Partial<Task> = {}): Task {
  return {
    task_id: TASK_ID,
    instruction: 'open chrome',
    source: 'text',
    state: 'planning',
    created_at: '2026-12-14T19:00:00Z',
    updated_at: '2026-12-14T19:00:00Z',
    steps: [],
    message: null,
    question: null,
    origin_device: 'Pixel',
    ...over,
  };
}

export function approval(over: Partial<Approval> = {}): Approval {
  return {
    approval_id: 'appr-1',
    task_id: TASK_ID,
    step_id: 'step-1',
    description: 'Type the message into ChatGPT',
    tool: 'keyboard_type',
    args: { text: 'hello', expected_process: 'chrome.exe' },
    step_hash: 'sha256:abc',
    reason: 'sends a message',
    expires_at: '2026-12-14T19:02:00Z',
    ...over,
  };
}
