import { initialState, pendingApprovalsForTask, reducer, taskList, type AppState } from '../src/state/reducer';
import type { AgentEvent } from '../src/protocol/types';
import { approval, ev, step, task, TASK_ID } from './helpers/fixtures';

const apply = (s: AppState, e: AgentEvent) => reducer(s, { kind: 'event', event: e });

describe('reducer: connection and control', () => {
  it('hello_ok sets status and control owner', () => {
    const s = apply(initialState, ev('hello_ok', { state: 'ready', busy: false, control_owner: 'ai' }));
    expect(s.controlOwner).toBe('ai');
    expect(s.status).toEqual({ state: 'ready', busy: false });
  });

  it('control_changed switches owner and remembers who', () => {
    const s = apply(initialState, ev('control_changed', { owner: 'human', by: 'Pixel 8' }));
    expect(s.controlOwner).toBe('human');
    expect(s.controlBy).toBe('Pixel 8');
  });

  it('stopped updates status', () => {
    const s = apply(initialState, ev('stopped', { state: 'stopped', stop_reason: 'stop:ws' }));
    expect(s.status?.state).toBe('stopped');
  });

  it('connection action is idempotent', () => {
    const s = reducer(initialState, { kind: 'connection', state: 'idle' });
    expect(s).toBe(initialState);
    expect(reducer(s, { kind: 'connection', state: 'online' }).connection).toBe('online');
  });

  it('resync_required flags a history refetch, tasks_loaded clears it', () => {
    let s = apply(initialState, ev('resync_required', {}));
    expect(s.needsResync).toBe(true);
    s = reducer(s, { kind: 'tasks_loaded', tasks: [] });
    expect(s.needsResync).toBe(false);
  });

  it('heartbeat does not change state', () => {
    expect(apply(initialState, ev('heartbeat', {}))).toBe(initialState);
  });
});

describe('reducer: tasks', () => {
  it('task_created adds the task and makes it current', () => {
    const s = apply(initialState, ev('task_created', { task: task() }));
    expect(s.currentTaskId).toBe(TASK_ID);
    expect(taskList(s).map((t) => t.task_id)).toEqual([TASK_ID]);
  });

  it('task_updated replaces state, message and question', () => {
    let s = apply(initialState, ev('task_created', { task: task() }));
    s = apply(
      s,
      ev('task_updated', {
        task: task({ state: 'needs_user_input', question: 'Which project?', updated_at: '2026-12-14T19:00:05Z' }),
      }),
    );
    expect(s.tasks[TASK_ID]?.state).toBe('needs_user_input');
    expect(s.tasks[TASK_ID]?.question).toBe('Which project?');
  });

  it('step_updated inserts and updates steps sorted by index', () => {
    let s = apply(initialState, ev('task_created', { task: task({ steps: [step(1)] }) }));
    s = apply(s, ev('step_updated', { task_id: TASK_ID, step: step(0, 'succeeded') }));
    s = apply(s, ev('step_updated', { task_id: TASK_ID, step: step(1, 'running') }));
    expect(s.tasks[TASK_ID]?.steps.map((x) => [x.index, x.state])).toEqual([
      [0, 'succeeded'],
      [1, 'running'],
    ]);
  });

  it('step_updated for an unknown task is ignored (history refetch fills it)', () => {
    const s = apply(initialState, ev('step_updated', { task_id: 'nope', step: step(0) }));
    expect(s.tasks).toEqual({});
  });

  it('tasks_loaded does not overwrite a newer live copy', () => {
    let s = apply(
      initialState,
      ev('task_updated', { task: task({ state: 'executing', updated_at: '2026-12-14T19:00:10Z' }) }),
    );
    s = reducer(s, {
      kind: 'tasks_loaded',
      tasks: [task({ state: 'planning', updated_at: '2026-12-14T19:00:01Z' })],
    });
    expect(s.tasks[TASK_ID]?.state).toBe('executing');
  });

  it('orders history newest first', () => {
    const s = reducer(initialState, {
      kind: 'tasks_loaded',
      tasks: [
        task({ task_id: 'a', created_at: '2026-12-14T10:00:00Z' }),
        task({ task_id: 'b', created_at: '2026-12-14T12:00:00Z' }),
      ],
    });
    expect(s.taskOrder).toEqual(['b', 'a']);
  });
});

describe('reducer: approvals', () => {
  it('approval_requested adds a pending approval for the task', () => {
    const s = apply(initialState, ev('approval_requested', { approval: approval() }));
    expect(pendingApprovalsForTask(s, TASK_ID)).toHaveLength(1);
    expect(s.approvals['appr-1']?.args).toEqual({ text: 'hello', expected_process: 'chrome.exe' });
  });

  it.each(['approved', 'rejected', 'expired'] as const)('approval_resolved(%s) removes it and records outcome', (d) => {
    let s = apply(initialState, ev('approval_requested', { approval: approval() }));
    s = apply(s, ev('approval_resolved', { approval_id: 'appr-1', decision: d }));
    expect(s.approvals).toEqual({});
    expect(s.approvalOutcomes['appr-1']).toBe(d);
  });

  it('a task reaching a terminal state drops its pending approvals', () => {
    let s = apply(initialState, ev('task_created', { task: task() }));
    s = apply(s, ev('approval_requested', { approval: approval() }));
    s = apply(s, ev('task_updated', { task: task({ state: 'cancelled' }) }));
    expect(s.approvals).toEqual({});
  });
});

describe('reducer: errors, screenshots, reset', () => {
  it('stores the last error event and clears it', () => {
    let s = apply(initialState, ev('error', { code: 'NOT_IN_CONTROL', message: 'take control first' }));
    expect(s.lastError?.code).toBe('NOT_IN_CONTROL');
    s = reducer(s, { kind: 'clear_error' });
    expect(s.lastError).toBeNull();
  });

  it('keeps the latest screenshot', () => {
    const shot = {
      mime: 'image/jpeg',
      image_base64: 'AAAA',
      width: 1280,
      height: 720,
      origin_x: 0,
      origin_y: 0,
      scale: 0.5,
      monitor: 0,
    };
    expect(apply(initialState, ev('screenshot', shot)).screenshot).toMatchObject(shot);
  });

  it('reset returns the initial state', () => {
    const s = apply(initialState, ev('task_created', { task: task() }));
    expect(reducer(s, { kind: 'reset' })).toBe(initialState);
  });
});

describe('reducer: snapshot after (re)connecting', () => {
  it('shows an approval that was requested while the phone was away', () => {
    const s = apply(
      initialState,
      ev('hello_ok', {
        state: 'ready',
        control_owner: 'ai',
        active_task: task({ state: 'awaiting_approval' }),
        pending_approvals: [approval()],
      }),
    );
    expect(pendingApprovalsForTask(s, TASK_ID)).toHaveLength(1);
    expect(s.currentTaskId).toBe(TASK_ID);
  });

  it('drops approvals the PC no longer lists', () => {
    let s = apply(initialState, ev('approval_requested', { approval: approval() }));
    s = apply(s, ev('hello_ok', { control_owner: 'ai', active_task: null, pending_approvals: [] }));
    expect(s.approvals).toEqual({});
  });

  it('does not bring back a finished task as the current one', () => {
    const s = apply(
      initialState,
      ev('hello_ok', { control_owner: 'ai', active_task: task({ state: 'failed' }), pending_approvals: [] }),
    );
    expect(s.currentTaskId).toBeNull();
  });

  it('follows the task that started while the phone was away', () => {
    let s = apply(initialState, ev('task_created', { task: task({ state: 'completed' }) }));
    const now = task({ task_id: 'other', state: 'executing' });
    s = apply(s, ev('hello_ok', { control_owner: 'ai', active_task: now, pending_approvals: [] }));
    expect(s.currentTaskId).toBe('other');
  });
});
