/**
 * TypeScript mirror of the JARVIS protocol v1 (packages/protocol/*.json) plus the
 * "Protocol v1 additions for Phases 2–5" in docs/API_PROTOCOL.md.
 *
 * Keep this file in sync with the desktop Pydantic models; the JSON Schemas are
 * the source of truth.
 */

export const PROTOCOL_VERSION = 1 as const;

/** Envelope TTL the phone uses (protocol allows ≤ 60 s). */
export const ENVELOPE_TTL_MS = 30_000;

// ---------------------------------------------------------------------------
// Error codes (errors.schema.json + Phase 2–5 additions)
// ---------------------------------------------------------------------------

export const ERROR_CODES = [
  'UNAUTHORIZED',
  'FORBIDDEN',
  'INVALID_ENVELOPE',
  'UNSUPPORTED_PROTOCOL',
  'PAYLOAD_TOO_LARGE',
  'EXPIRED',
  'CLOCK_SKEW',
  'DUPLICATE_REQUEST',
  'UNKNOWN_COMMAND',
  'UNKNOWN_TOOL',
  'INVALID_ARGS',
  'POLICY_DENIED',
  'APPROVAL_REQUIRED',
  'APP_NOT_ALLOWED',
  'APP_NOT_FOUND',
  'OUT_OF_BOUNDS',
  'FOCUS_MISMATCH',
  'FOCUS_FAILED',
  'TARGET_ELEVATED',
  'AGENT_STOPPED',
  'BUSY',
  'RATE_LIMITED',
  'TOOL_TIMEOUT',
  'TOOL_FAILED',
  'INTERNAL',
  // Phase 2–5
  'CONTROL_HELD_BY_HUMAN',
  'NOT_IN_CONTROL',
  'TASK_NOT_FOUND',
  'APPROVAL_NOT_FOUND',
  'APPROVAL_MISMATCH',
  'PAIRING_FAILED',
  'PLANNER_UNAVAILABLE',
  'PLANNER_ERROR',
  'UNSUPPORTED_MEDIA',
  'HANDED_OVER',
] as const;
export type ErrorCode = (typeof ERROR_CODES)[number];

export interface ErrorPayload {
  code: ErrorCode;
  message: string;
}

// ---------------------------------------------------------------------------
// Commands (client -> agent)
// ---------------------------------------------------------------------------

/** A BCP-47 tag ('es', 'pt-BR'); PCs older than 0.8 also send 'banglish' and 'mixed'. */
export type Language = string;
/** Same rule as the PC (LANGUAGE_PATTERN in envelopes.py). */
export const LANGUAGE_RE = /^([a-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}|banglish|mixed)$/;
export type TaskSource = 'text' | 'voice';

export type ManualTool =
  | 'mouse_move'
  | 'mouse_click'
  | 'mouse_scroll'
  | 'keyboard_type'
  | 'keyboard_press'
  | 'keyboard_hotkey';

export interface MouseMoveArgs {
  x: number;
  y: number;
  expected_process?: string | null;
}
export interface MouseClickArgs {
  x: number;
  y: number;
  button?: 'left' | 'right' | 'middle';
  count?: 1 | 2;
  expected_process?: string | null;
}
export interface MouseScrollArgs {
  x: number;
  y: number;
  /** -20..20, positive = up (Windows wheel convention). */
  notches: number;
  expected_process?: string | null;
}
export interface KeyboardTypeArgs {
  /** 1..500 chars, no control characters. */
  text: string;
  expected_process?: string | null;
}
export interface KeyboardPressArgs {
  key: string;
  expected_process?: string | null;
}
export interface KeyboardHotkeyArgs {
  /** 2..4 keys. */
  keys: string[];
  expected_process?: string | null;
}

export interface ManualToolArgs {
  mouse_move: MouseMoveArgs;
  mouse_click: MouseClickArgs;
  mouse_scroll: MouseScrollArgs;
  keyboard_type: KeyboardTypeArgs;
  keyboard_press: KeyboardPressArgs;
  keyboard_hotkey: KeyboardHotkeyArgs;
}

export type ManualInputPayload = {
  [K in ManualTool]: { tool: K; args: ManualToolArgs[K] };
}[ManualTool];

export type VoiceState = 'listening' | 'thinking' | 'off';

/** Map of command type -> payload shape. */
export interface CommandPayloads {
  'tool.invoke': { tool: string; args?: Record<string, unknown> };
  'status.get': Record<string, never>;
  emergency_stop: Record<string, never>;
  resume: Record<string, never>;
  'task.submit': { instruction: string; source: TaskSource; language: Language | null };
  'task.cancel': { task_id: string };
  'task.pause': { task_id: string };
  'task.resume': { task_id: string };
  'task.answer': { task_id: string; answer: string };
  /** The user talked while the task was running. */
  'task.say': { task_id: string; text: string };
  'approval.respond': {
    approval_id: string;
    decision: Decision;
    step_hash: string;
  };
  'control.take': Record<string, never>;
  'control.release': Record<string, never>;
  /** What the microphone is doing, for the water ball on the PC. */
  'voice.state': { state: VoiceState };
  /** Opens the page on the PC where AI is turned on. */
  'ai.setup': Record<string, never>;
  'manual.input': ManualInputPayload;
  'screen.capture': { monitor: number; max_width: number; after?: number };
  'routine.save': { task_id: string; name: string };
  'routine.run': { routine_id: number };
  'routine.delete': { routine_id: number };
}

export type CommandType = keyof CommandPayloads;

export interface CommandEnvelope<T extends CommandType = CommandType> {
  protocol: typeof PROTOCOL_VERSION;
  request_id: string;
  issued_at: string;
  expires_at: string;
  type: T;
  task_id: string | null;
  payload: CommandPayloads[T];
}

/** First frame on the WebSocket (not an envelope). */
export interface HelloFrame {
  type: 'hello';
  last_seq: number | null;
  boot_id: string | null;
}

// Limits from the protocol
export const MAX_INSTRUCTION_LEN = 2000;
export const MAX_ANSWER_LEN = 500;
export const MAX_KEYBOARD_TYPE_LEN = 500;
export const SCREEN_MAX_WIDTH_MIN = 320;
export const SCREEN_MAX_WIDTH_MAX = 1600;
export const MAX_AUDIO_BYTES = 4 * 1024 * 1024;
export const MAX_AUDIO_SECONDS = 60;

// ---------------------------------------------------------------------------
// Domain objects
// ---------------------------------------------------------------------------

export type TaskState =
  | 'created'
  | 'planning'
  | 'executing'
  | 'awaiting_approval'
  | 'verifying'
  | 'paused'
  | 'needs_user_input'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'connection_lost';

export const TERMINAL_TASK_STATES: readonly TaskState[] = [
  'completed',
  'failed',
  'cancelled',
];

export type StepState =
  | 'pending'
  | 'awaiting_approval'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'rejected'
  | 'skipped';

export interface Step {
  step_id: string;
  index: number;
  description: string;
  tool: string;
  args_preview: Record<string, unknown>;
  state: StepState;
  error_code: ErrorCode | string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface Task {
  task_id: string;
  instruction: string;
  source: TaskSource;
  state: TaskState;
  created_at: string;
  updated_at: string;
  steps: Step[];
  message: string | null;
  question: string | null;
  origin_device: string | null;
  /** Its steps can be kept as a routine (PCs older than 0.8 do not send it). */
  can_save?: boolean;
}

/** The steps of a finished task, kept on the PC under a name to run again. */
export interface Routine {
  routine_id: number;
  name: string;
  request: string;
  steps: string[];
}
export const MAX_ROUTINE_NAME = 60;

/** `approve_task`: the offered app or website, until the task ends. */
export type Decision = 'approve' | 'approve_task' | 'reject';

export interface Approval {
  approval_id: string;
  task_id: string;
  step_id: string;
  description: string;
  tool: string;
  args: Record<string, unknown>;
  step_hash: string;
  reason: string;
  /** What one OK can cover until the task ends. Null or missing: only this one step. */
  scope?: { kind: 'app' | 'website'; name: string; opens: boolean } | null;
  expires_at: string;
  /** Captured by the PC agent (not the model): the window that will receive the action. */
  target_window?: { hwnd: number; process: string; title: string | null } | null;
  /** For clicks: a JPEG crop around the click point, with the point marked by point_x/point_y. */
  preview?: {
    mime: string;
    image_base64: string;
    width: number;
    height: number;
    point_x: number;
    point_y: number;
  } | null;
}

export type ControlOwner = 'ai' | 'human';

/** Phase 1 status payload (api/app.py `_status_payload`). Extra keys tolerated. */
export interface StatusPayload {
  version?: string;
  platform?: string;
  adapter?: string;
  state?: 'ready' | 'stopped' | string;
  stop_reason?: string | null;
  busy?: boolean;
  uptime_s?: number;
  tools?: string[];
  apps?: string[];
  control_owner?: ControlOwner;
  planner?: 'configured' | 'not_configured' | string;
  /** Whether the AI on the PC understands speech (since 0.9). */
  can_listen?: boolean;
  /** Whether the PC answers screen.capture when something changes (since 0.12). */
  live_screen?: boolean;
  /** Whether manual input may be any key, also the Windows key (since 0.13). */
  all_keys?: boolean;
  /** Whether the PC knows task.say (since 0.13). */
  can_interrupt?: boolean;
  /** The only phone that may use JARVIS now, chosen on the PC (since 0.13). */
  handed_to?: { device_id: string; name: string } | null;
  /** The AI does not ask for an OK; switched on the PC (since 0.13). */
  full_access?: boolean;
  /** The current task, or the last one after it ended (check its state). */
  active_task?: Task | null;
  pending_approvals?: Approval[];
  [key: string]: unknown;
}

export interface ScreenshotPayload {
  mime: 'image/jpeg' | string;
  image_base64: string;
  width: number;
  height: number;
  origin_x: number;
  origin_y: number;
  /** screen_px = image_px / scale + origin */
  scale: number;
  monitor: number;
  /** Since 0.12, for a phone that said which picture it has. */
  id?: number;
  /** Nothing changed; there is no picture in this answer. */
  same?: boolean;
  /** This is only a part of the picture with the number `base`. */
  part?: { base: number; left: number; top: number; width: number; height: number };
}

// ---------------------------------------------------------------------------
// Events (agent -> client)
// ---------------------------------------------------------------------------

export interface EventPayloads {
  tool_result: { tool: string; result: Record<string, unknown> };
  error: ErrorPayload;
  status: StatusPayload;
  stopped: StatusPayload;
  resumed: StatusPayload;
  hello_ok: StatusPayload & { control_owner: ControlOwner };
  heartbeat: Record<string, never>;
  resync_required: Record<string, never>;
  task_created: { task: Task };
  task_updated: { task: Task };
  step_updated: { task_id: string; step: Step };
  approval_requested: { approval: Approval };
  approval_resolved: {
    approval_id: string;
    decision: 'approved' | 'rejected' | 'expired';
  };
  control_changed: { owner: ControlOwner; by: string | null };
  screenshot: ScreenshotPayload;
  routines_changed: { routines: Routine[] };
}

export type EventType = keyof EventPayloads;

export interface EventEnvelopeOf<T extends EventType> {
  protocol: typeof PROTOCOL_VERSION;
  event_id: string;
  seq: number;
  boot_id: string;
  ts: string;
  type: T;
  request_id: string | null;
  task_id: string | null;
  payload: EventPayloads[T];
}

/** Discriminated union over all event types. */
export type AgentEvent = { [K in EventType]: EventEnvelopeOf<K> }[EventType];

/** Which event type answers which command (docs/API_PROTOCOL.md). `error` is always possible. */
export const RESPONSE_EVENT: { [K in CommandType]: EventType } = {
  'tool.invoke': 'tool_result',
  'status.get': 'status',
  emergency_stop: 'stopped',
  resume: 'resumed',
  'task.submit': 'task_created',
  'task.cancel': 'task_updated',
  'task.pause': 'task_updated',
  'task.resume': 'task_updated',
  'task.answer': 'task_updated',
  'task.say': 'task_updated',
  'approval.respond': 'approval_resolved',
  'control.take': 'control_changed',
  'control.release': 'control_changed',
  'voice.state': 'status',
  'ai.setup': 'status',
  'manual.input': 'tool_result',
  'screen.capture': 'screenshot',
  'routine.save': 'routines_changed',
  'routine.run': 'task_created',
  'routine.delete': 'routines_changed',
};

// ---------------------------------------------------------------------------
// HTTP bodies
// ---------------------------------------------------------------------------

export interface PairRequest {
  code: string;
  device_name: string;
}
export interface PairResponse {
  device_id: string;
  device_secret: string;
  agent_name: string;
}
export interface TranscribeResponse {
  text: string;
  language: Language;
}

/** Minimal runtime check for something that looks like an event envelope. */
export function isEventEnvelope(v: unknown): v is AgentEvent {
  if (typeof v !== 'object' || v === null) return false;
  const o = v as Record<string, unknown>;
  return (
    typeof o.type === 'string' &&
    typeof o.event_id === 'string' &&
    typeof o.seq === 'number' &&
    typeof o.boot_id === 'string'
  );
}
