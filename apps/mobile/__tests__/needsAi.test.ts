import { cannotListen, needsAi } from '../src/features/ai/needsAi';
import { AgentRequestError } from '../src/services/agentClient';

it('knows from the status whether JARVIS can hear', () => {
  expect(cannotListen({ planner: 'not_configured', can_listen: false })).toBe(true);
  expect(cannotListen({ planner: 'configured', can_listen: true })).toBe(false);
  // An AI that runs on the PC itself has no ears.
  expect(cannotListen({ planner: 'configured', can_listen: false })).toBe(true);
});

it('trusts a PC with an older JARVIS, or none yet, to say so itself', () => {
  expect(cannotListen({ planner: 'not_configured' })).toBe(true);
  expect(cannotListen({ planner: 'configured' })).toBe(false);
  expect(cannotListen({})).toBe(false);
  expect(cannotListen(null)).toBe(false);
});

it('tells a missing AI from other problems', () => {
  expect(needsAi(new AgentRequestError('PLANNER_UNAVAILABLE', ''))).toBe(true);
  expect(needsAi(new AgentRequestError('BUSY', ''))).toBe(false);
  expect(needsAi(new Error('PLANNER_UNAVAILABLE'))).toBe(false);
});
