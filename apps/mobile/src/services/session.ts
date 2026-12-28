import { later, said, t } from '../i18n/language';
import { AgentClient, AgentRequestError, toWsUrl } from './agentClient';
import {
  authHeader,
  clearCredential,
  loadCredential,
  saveCredential,
  type DeviceCredential,
} from './credentials';
import { HttpError, getSimple, httpStop, listRoutines, listTasks } from './http';
import type { Route } from './link/dial';
import { newDirect } from './link/target';
import { apiOf, socketOf } from './reach';
import { fastestStop } from './stopRace';
import { skewOffset } from '../protocol/envelope';
import { setPairingNotice, setPairingStatus } from '../features/pairing/pairingState';
import { store } from '../state/store';
import { uuidv4 } from '../util/uuid';
import type {
  Decision,
  AgentEvent,
  CommandPayloads,
  CommandType,
  Language,
  ManualInputPayload,
  VoiceState,
  TaskSource,
} from '../protocol/types';

/**
 * App-wide session: one credential, one AgentClient, wired into the store.
 * Screens call the helpers below; they never touch the socket directly.
 */
let credential: DeviceCredential | null = null;
let client: AgentClient | null = null;
let unsubscribers: Array<() => void> = [];
let clockOffsetMs = 0;
let lastAuthProbe = 0;

/** The phone's clock corrected to the PC's (see skewOffset). */
export function serverNow(): number {
  return Date.now() + clockOffsetMs;
}

/** How far the PC's clock is ahead of this phone's (0 when they agree). */
export function clockOffset(): number {
  return clockOffsetMs;
}

export const REMOVED_NOTICE = later(
  'This device is no longer paired with the PC (it was removed there, or JARVIS was reinstalled). Pair it again.',
);

const sameKey = (a: DeviceCredential | null, b: DeviceCredential) =>
  a !== null && a.deviceId === b.deviceId && a.secret === b.secret;

/** The PC refused this credential: forget it and go back to pairing. */
async function onCredentialRejected(c: DeviceCredential): Promise<void> {
  // Tabs of one browser share the storage. Another one may have paired again since.
  const stored = await loadCredential().catch(() => null);
  if (credential !== c) return;
  if (stored && !sameKey(stored, c)) {
    startSession(stored);
    return;
  }
  await unpair().catch(() => undefined); // gone from memory at least
  setPairingNotice(t(REMOVED_NOTICE));
  setPairingStatus('unpaired');
}

/**
 * The socket can't tell "PC unreachable" from "credential refused" (the server
 * closes before accepting). While offline, ask over HTTP at most every 30 s.
 */
function probeCredential(): void {
  const c = credential;
  const now = Date.now();
  if (!c || now - lastAuthProbe < 30_000) return;
  lastAuthProbe = now;
  listTasks(apiOf(c), 1)
    .then((tasks) => {
      if (credential === c) store.dispatch({ kind: 'tasks_loaded', tasks });
    })
    .catch((e) => {
      if (e instanceof HttpError && e.status === 401 && credential === c) void onCredentialRejected(c);
    });
}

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
    envelopeDeps: { uuid: uuidv4, now: serverNow },
    ...socketOf(c, (r, about) => onConnected(c, r, about)),
  });
  lastAuthProbe = 0;
  unsubscribers = [
    ac.onStateChange((s) => {
      store.dispatch({ kind: 'connection', state: s });
      if (s === 'offline' || s === 'reconnecting') probeCredential();
    }),
    ac.onEvent((ev) => handleEvent(ev)),
  ];
  client = ac;
  ac.start();
  void refreshTasks();
}

let route: Route | null = null;

/** The PC tells its address in the home network each time: it may have a new one. */
function onConnected(c: DeviceCredential, r: Route, about: Record<string, unknown>): void {
  route = r;
  if (!c.link || credential !== c) return;
  const direct = newDirect(c.link, about.direct);
  if (!direct) return;
  c.link.direct = direct;
  void loadCredential()
    .then((stored) => (sameKey(stored, c) ? saveCredential(c) : undefined))
    .catch(() => undefined); // it is told again with the next connection
}

/** Shown in the settings. */
export function describeRoute(): string {
  if (!credential?.link) return credential?.baseUrl ?? '—';
  if (store.getState().connection !== 'online') return '—';
  return route === 'direct' ? t('Directly over your Wi-Fi') : t('Through the relay, which cannot read it');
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
  if (ev.type === 'hello_ok') {
    clockOffsetMs = skewOffset(Date.parse(ev.ts), Date.now());
    void refreshRoutines();
    void refreshSimple();
  }
  store.dispatch({ kind: 'event', event: ev });
  if (ev.type === 'resync_required') void refreshTasks();
}

/** Whether the PC answered. */
export async function refreshTasks(limit = 20): Promise<boolean> {
  const c = credential;
  if (!c) return false;
  try {
    const tasks = await listTasks(apiOf(c), limit);
    // Another PC may have been paired meanwhile.
    if (credential !== c) return false;
    store.dispatch({ kind: 'tasks_loaded', tasks });
    return true;
  } catch (e) {
    // Offline: the History screen shows what we have.
    if (e instanceof HttpError && e.status === 401 && credential === c) void onCredentialRejected(c);
    return false;
  }
}

async function refreshRoutines(): Promise<void> {
  const c = credential;
  if (!c) return;
  try {
    const routines = await listRoutines(apiOf(c));
    if (credential === c) store.dispatch({ kind: 'routines_loaded', routines });
  } catch {
    // Not worth an error: they load again with the next connection.
  }
}

async function refreshSimple(): Promise<void> {
  const c = credential;
  if (!c) return;
  const simple = await getSimple(apiOf(c)).catch(() => null);
  if (credential === c) store.dispatch({ kind: 'simple_loaded', simple });
}

function requireClient(): AgentClient {
  if (!client) throw new AgentRequestError('NOT_CONNECTED', 'not paired');
  return client;
}

export async function send<T extends CommandType>(
  type: T,
  payload: CommandPayloads[T],
  taskId: string | null = null,
): Promise<AgentEvent> {
  const c = requireClient();
  try {
    return await c.request(type, payload, taskId);
  } catch (e) {
    const clock = e instanceof AgentRequestError && (e.code === 'CLOCK_SKEW' || e.code === 'EXPIRED');
    if (!clock || !e.event || client !== c) throw e;
    // One of the clocks was corrected since we connected. The PC did nothing, so once more.
    clockOffsetMs = skewOffset(Date.parse(e.event.ts), Date.now());
    return c.request(type, payload, taskId);
  }
}

export function submitTask(instruction: string, source: TaskSource, language: Language | null) {
  return send('task.submit', { instruction, source, language });
}

/**
 * Emergency stop: over the socket, and also POST /v1/stop if the socket fails
 * or does not answer quickly, so a half-dead socket can't swallow or delay it.
 */
export async function emergencyStop(): Promise<'ws' | 'http'> {
  const c = credential;
  if (!c || !client) throw new AgentRequestError('NOT_CONNECTED', 'not paired');
  const viaSocket = client.request('emergency_stop', {}).then(
    () => 'ws' as const,
    (e: unknown) => {
      // An `error` event means the agent got it.
      if (e instanceof AgentRequestError && e.event) return 'ws' as const;
      throw e;
    },
  );
  return fastestStop(viaSocket, async () => {
    await httpStop(apiOf(c));
    return 'http' as const;
  });
}

export const taskCommand = (
  type: 'task.cancel' | 'task.pause' | 'task.resume',
  taskId: string,
) => send(type, { task_id: taskId }, taskId);

export const saveRoutine = (taskId: string, name: string) =>
  send('routine.save', { task_id: taskId, name });
export const runRoutine = (routineId: number) => send('routine.run', { routine_id: routineId });
export const deleteRoutine = (routineId: number) =>
  send('routine.delete', { routine_id: routineId });

export const answerTask = (taskId: string, answer: string) =>
  send('task.answer', { task_id: taskId, answer }, taskId);

/** What the user says while the task runs. PCs before 0.13 do not know it (status.can_interrupt). */
export const sayToTask = (taskId: string, text: string) =>
  send('task.say', { task_id: taskId, text }, taskId);

export const respondApproval = (
  approvalId: string,
  taskId: string,
  decision: Decision,
  stepHash: string,
) => send('approval.respond', { approval_id: approvalId, decision, step_hash: stepHash }, taskId);

/** Only for show on the PC: older versions do not know it, and no answer is needed. */
export function showVoice(state: VoiceState): void {
  if (client) void client.request('voice.state', { state }).catch(() => undefined);
}

/** The PC opens the page where AI is turned on. */
export const openAiSetup = () => send('ai.setup', {});

export const takeControl = () => send('control.take', {});
export const releaseControl = () => send('control.release', {});
export const manualInput = (p: ManualInputPayload) => send('manual.input', p);
/** `after`: the picture that is here; the PC answers when there is another one. */
export const captureScreen = (maxWidth = 1280, monitor = 0, after?: number) =>
  send('screen.capture', { monitor, max_width: maxWidth, ...(after === undefined ? {} : { after }) });

export function describeError(e: unknown): string {
  if (e instanceof AgentRequestError) {
    switch (e.code) {
      case 'NOT_CONNECTED':
        return t('Not connected to the PC.');
      case 'CONNECTION_LOST':
        return t('Connection lost before the PC answered. Check the task list before retrying.');
      case 'TIMEOUT':
        return t('The PC did not answer in time.');
      case 'NOT_IN_CONTROL':
        return t('Take control first.');
      case 'CONTROL_HELD_BY_HUMAN':
        return t('Someone has manual control of the PC. Open Remote control and press "Give back to AI" first.');
      case 'HANDED_OVER':
        return t('JARVIS is handed over to another phone. Take it back in the JARVIS window on the PC.');
      case 'AGENT_STOPPED':
        return t('JARVIS is stopped. Press "Resume JARVIS" to use it again.');
      case 'PLANNER_UNAVAILABLE':
        return t('No AI key is set up on the PC. Open the JARVIS window there and add a free one.');
      case 'APPROVAL_MISMATCH':
        return t('This approval expired or no longer matches the step.');
      case 'CLOCK_SKEW':
      case 'EXPIRED':
        return t("The phone's and PC's clocks disagree. Turn on automatic date & time on both, then try again.");
      default:
        return said(e.message) === e.message ? `${e.code}: ${e.message}` : said(e.message);
    }
  }
  if (e instanceof Error) return said(e.message);
  return String(e);
}
