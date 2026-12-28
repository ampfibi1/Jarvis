import type {
  AgentEvent,
  Approval,
  ControlOwner,
  ErrorPayload,
  Routine,
  StatusPayload,
  Step,
  Task,
} from '../protocol/types';
import { follow, type Shot } from '../features/screen/picture';
import type { Simple } from '../features/voice/simple';
import type { ConnectionState } from '../services/agentClient';

export type ApprovalOutcome = 'approved' | 'rejected' | 'expired';

export interface AppState {
  connection: ConnectionState;
  status: StatusPayload | null;
  controlOwner: ControlOwner | null;
  /** Device name that last changed control (from control_changed.by). */
  controlBy: string | null;
  tasks: Record<string, Task>;
  /** Newest first. */
  taskOrder: string[];
  /** Task the user most recently submitted / is following. */
  currentTaskId: string | null;
  /** Saved on the PC, by name. */
  routines: Routine[];
  /** What the PC does at once, without its AI. */
  simple: Simple | null;
  /** Pending approvals by approval_id. */
  approvals: Record<string, Approval>;
  /** Final outcome of approvals we saw resolved. */
  approvalOutcomes: Record<string, ApprovalOutcome>;
  screenshot: Shot | null;
  /** Server said our resume point is gone; fetch /v1/tasks. */
  needsResync: boolean;
  lastError: (ErrorPayload & { at: string }) | null;
}

export const initialState: AppState = {
  connection: 'idle',
  status: null,
  controlOwner: null,
  controlBy: null,
  tasks: {},
  taskOrder: [],
  currentTaskId: null,
  routines: [],
  simple: null,
  approvals: {},
  approvalOutcomes: {},
  screenshot: null,
  needsResync: false,
  lastError: null,
};

export type Action =
  | { kind: 'connection'; state: ConnectionState }
  | { kind: 'event'; event: AgentEvent }
  | { kind: 'tasks_loaded'; tasks: Task[] }
  | { kind: 'routines_loaded'; routines: Routine[] }
  | { kind: 'simple_loaded'; simple: Simple | null }
  | { kind: 'clear_error' }
  | { kind: 'reset' };

export function reducer(state: AppState, action: Action): AppState {
  switch (action.kind) {
    case 'connection':
      return state.connection === action.state ? state : { ...state, connection: action.state };
    case 'event':
      return applyEvent(state, action.event);
    case 'tasks_loaded': {
      let next = state;
      // Loaded history is older than live events; only fill gaps or newer copies.
      for (const t of action.tasks) next = upsertTask(next, t, false);
      return { ...next, needsResync: false };
    }
    case 'routines_loaded':
      return { ...state, routines: action.routines };
    case 'simple_loaded':
      return { ...state, simple: action.simple };
    case 'clear_error':
      return state.lastError ? { ...state, lastError: null } : state;
    case 'reset':
      return initialState;
    default:
      return state;
  }
}

export function applyEvent(state: AppState, ev: AgentEvent): AppState {
  switch (ev.type) {
    case 'hello_ok': {
      const { control_owner, ...status } = ev.payload;
      return applySnapshot({ ...state, status, controlOwner: control_owner }, ev.payload);
    }
    case 'status':
    case 'stopped':
    case 'resumed':
      return applySnapshot(
        { ...state, status: ev.payload, controlOwner: ev.payload.control_owner ?? state.controlOwner },
        ev.payload,
      );
    case 'heartbeat':
    case 'tool_result':
      return state;
    case 'resync_required':
      return { ...state, needsResync: true };
    case 'error':
      return { ...state, lastError: { ...ev.payload, at: ev.ts } };
    case 'task_created': {
      const next = upsertTask(state, ev.payload.task, true);
      return { ...next, currentTaskId: ev.payload.task.task_id };
    }
    case 'task_updated':
      return upsertTask(state, ev.payload.task, true);
    case 'step_updated':
      return upsertStep(state, ev.payload.task_id, ev.payload.step);
    case 'approval_requested': {
      const a = ev.payload.approval;
      return { ...state, approvals: { ...state.approvals, [a.approval_id]: a } };
    }
    case 'approval_resolved': {
      const { approval_id, decision } = ev.payload;
      const { [approval_id]: _removed, ...rest } = state.approvals;
      return {
        ...state,
        approvals: rest,
        approvalOutcomes: { ...state.approvalOutcomes, [approval_id]: decision },
      };
    }
    case 'control_changed':
      return { ...state, controlOwner: ev.payload.owner, controlBy: ev.payload.by ?? null };
    case 'routines_changed':
      return { ...state, routines: ev.payload.routines };
    case 'screenshot':
      return { ...state, screenshot: follow(state.screenshot, ev.payload) };
    default:
      return state;
  }
}

/**
 * The agent's status lists the task it is on and every approval still open.
 * Without this, an approval requested while the phone was away never showed up.
 */
function applySnapshot(state: AppState, p: StatusPayload): AppState {
  let next = state;
  if (p.active_task) {
    next = upsertTask(next, p.active_task, true);
    const followed = next.currentTaskId ? next.tasks[next.currentTaskId] : undefined;
    // Also when another one started while the phone was away and the old one is over.
    if ((!followed || isTerminal(followed)) && !isTerminal(p.active_task)) {
      next = { ...next, currentTaskId: p.active_task.task_id };
    }
  }
  if (Array.isArray(p.pending_approvals)) {
    next = {
      ...next,
      approvals: Object.fromEntries(p.pending_approvals.map((a) => [a.approval_id, a])),
    };
  }
  return next;
}

function upsertTask(state: AppState, task: Task, live: boolean): AppState {
  const existing = state.tasks[task.task_id];
  if (existing && !live && existing.updated_at >= task.updated_at) return state;
  const merged: Task = {
    ...task,
    steps: [...(task.steps ?? [])].sort((a, b) => a.index - b.index),
  };
  const order = state.taskOrder.includes(task.task_id)
    ? state.taskOrder
    : sortOrder([...state.taskOrder, task.task_id], { ...state.tasks, [task.task_id]: merged });
  let approvals = state.approvals;
  if (isTerminal(merged)) {
    // A finished task cannot have live approvals.
    approvals = Object.fromEntries(
      Object.entries(approvals).filter(([, a]) => a.task_id !== task.task_id),
    );
  }
  return { ...state, tasks: { ...state.tasks, [task.task_id]: merged }, taskOrder: order, approvals };
}

function upsertStep(state: AppState, taskId: string, step: Step): AppState {
  const task = state.tasks[taskId];
  if (!task) return state; // unknown task: history fetch will fill it in
  const steps = task.steps.filter((s) => s.step_id !== step.step_id);
  steps.push(step);
  steps.sort((a, b) => a.index - b.index);
  return { ...state, tasks: { ...state.tasks, [taskId]: { ...task, steps } } };
}

function sortOrder(ids: string[], tasks: Record<string, Task>): string[] {
  return [...ids].sort((a, b) => {
    const ta = tasks[a]?.created_at ?? '';
    const tb = tasks[b]?.created_at ?? '';
    return ta < tb ? 1 : ta > tb ? -1 : 0;
  });
}

export function isTerminal(task: Task): boolean {
  return task.state === 'completed' || task.state === 'failed' || task.state === 'cancelled';
}

// ---------------------------------------------------------------- selectors

export function pendingApprovalsForTask(state: AppState, taskId: string): Approval[] {
  return Object.values(state.approvals).filter((a) => a.task_id === taskId);
}

export function allPendingApprovals(state: AppState): Approval[] {
  return Object.values(state.approvals);
}

export function taskList(state: AppState): Task[] {
  return state.taskOrder.map((id) => state.tasks[id]).filter((t): t is Task => t !== undefined);
}
