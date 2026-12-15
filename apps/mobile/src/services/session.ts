import { AgentClient, AgentRequestError, toWsUrl } from './agentClient';
import { authHeader, clearCredential, loadCredential, type DeviceCredential } from './credentials';
import { httpStop, listTasks } from './http';
import { store } from '../state/store';
import { uuidv4 } from '../util/uuid';
import type {
  AgentEvent,
  CommandPayloads,
  CommandType,
  Language,
  ManualInputPayload,
  TaskSource,
} from '../protocol/types';

/**
 * App-wide session: one credential, one AgentClient, wired into the store.
 * Screens call the helpers below; they never touch the socket directly.
 */
let credential: DeviceCredential | null = null;
let client: AgentClient | null = null;
let unsubscribers: Array<() => void> = [];

export function currentCredential(): DeviceCredential | null {
  return credential;
}

export async function restoreSession(): Promise<DeviceCredential | null> {
  const c = await loadCredential();
  if (c) startSession(c);
  return c;
}

export function startSession(c: DeviceCredential): void {
  endSession();
  credential = c;
  const ac = new AgentClient({
    wsUrl: toWsUrl(c.baseUrl),
    authorization: authHeader(c),
    envelopeDeps: { uuid: uuidv4, now: Date.now },
  });
  unsubscribers = [
    ac.onStateChange((s) => store.dispatch({ kind: 'connection', state: s })),
    ac.onEvent((ev) => handleEvent(ev)),
  ];
  client = ac;
  ac.start();
  void refreshTasks();
}

export function endSession(): void {
  for (const u of unsubscribers) u();
  unsubscribers = [];
  client?.stop();
  client = null;
  credential = null;
  store.dispatch({ kind: 'reset' });
}

export async function unpair(): Promise<void> {
  endSession();
  await clearCredential();
}

export function reconnectNow(): void {
  client?.reconnectNow();
}

function handleEvent(ev: AgentEvent): void {
  store.dispatch({ kind: 'event', event: ev });
  if (ev.type === 'resync_required') void refreshTasks();
}

export async function refreshTasks(limit = 20): Promise<void> {
  const c = credential;
  if (!c) return;
  try {
    const tasks = await listTasks({ baseUrl: c.baseUrl, authorization: authHeader(c) }, limit);
    store.dispatch({ kind: 'tasks_loaded', tasks });
  } catch {
    /* offline: the History screen shows what we have */
  }
}

function requireClient(): AgentClient {
  if (!client) throw new AgentRequestError('NOT_CONNECTED', 'not paired');
  return client;
}

export function send<T extends CommandType>(
  type: T,
  payload: CommandPayloads[T],
  taskId: string | null = null,
): Promise<AgentEvent> {
  return requireClient().request(type, payload, taskId);
}

export function submitTask(instruction: string, source: TaskSource, language: Language | null) {
  return send('task.submit', { instruction, source, language });
}

/**
 * Emergency stop: over the socket when possible, otherwise POST /v1/stop.
 * Both are tried if the socket send fails, so a half-dead socket can't swallow it.
 */
export async function emergencyStop(): Promise<'ws' | 'http'> {
  const c = credential;
  if (client) {
    try {
      await client.request('emergency_stop', {});
      return 'ws';
    } catch (e) {
      // An `error` event means the agent got it; anything else -> try HTTP.
      if (e instanceof AgentRequestError && e.event) return 'ws';
    }
  }
  if (!c) throw new AgentRequestError('NOT_CONNECTED', 'not paired');
  await httpStop({ baseUrl: c.baseUrl, authorization: authHeader(c) });
  return 'http';
}

export const taskCommand = (
  type: 'task.cancel' | 'task.pause' | 'task.resume',
  taskId: string,
) => send(type, { task_id: taskId }, taskId);

export const answerTask = (taskId: string, answer: string) =>
  send('task.answer', { task_id: taskId, answer }, taskId);

export const respondApproval = (
  approvalId: string,
  taskId: string,
  decision: 'approve' | 'reject',
  stepHash: string,
) => send('approval.respond', { approval_id: approvalId, decision, step_hash: stepHash }, taskId);

export const takeControl = () => send('control.take', {});
export const releaseControl = () => send('control.release', {});
export const manualInput = (p: ManualInputPayload) => send('manual.input', p);
export const captureScreen = (maxWidth = 1280, monitor = 0) =>
  send('screen.capture', { monitor, max_width: maxWidth });

export function describeError(e: unknown): string {
  if (e instanceof AgentRequestError) {
    switch (e.code) {
      case 'NOT_CONNECTED':
        return 'Not connected to the PC.';
      case 'CONNECTION_LOST':
        return 'Connection lost before the PC answered. Check the task list before retrying.';
      case 'TIMEOUT':
        return 'The PC did not answer in time.';
      case 'NOT_IN_CONTROL':
        return 'Take control first.';
      case 'CONTROL_HELD_BY_HUMAN':
        return 'You have control; give it back so the AI can continue.';
      case 'AGENT_STOPPED':
        return 'The agent is stopped (emergency stop). Resume it on the PC.';
      case 'PLANNER_UNAVAILABLE':
        return 'The AI planner is not configured on the PC (Gemini key missing?).';
      case 'APPROVAL_MISMATCH':
        return 'This approval expired or no longer matches the step.';
      default:
        return `${e.code}: ${e.message}`;
    }
  }
  if (e instanceof Error) return e.message;
  return String(e);
}
