import type { StatusPayload } from '../../protocol/types';
import { AgentRequestError } from '../../services/agentClient';

/** The PC has no AI that understands speech. A PC that does not say so is asked. */
export function cannotListen(status: StatusPayload | null): boolean {
  return status?.can_listen === false || status?.planner === 'not_configured';
}

/** The PC refused a request because it needs AI. */
export function needsAi(e: unknown): boolean {
  return e instanceof AgentRequestError && e.code === 'PLANNER_UNAVAILABLE';
}
