import { MAX_INSTRUCTION_LEN } from '../../protocol/types';
import { isStopCommand } from '../voice/stopWords';

export type Submission =
  | { kind: 'empty' }
  | { kind: 'stop' }
  | { kind: 'too_long'; length: number }
  | { kind: 'task'; instruction: string };

/** Decides what the Send button does with the (possibly edited) text. */
export function decideSubmission(text: string): Submission {
  const instruction = text.trim();
  if (!instruction) return { kind: 'empty' };
  if (isStopCommand(instruction)) return { kind: 'stop' };
  if (instruction.length > MAX_INSTRUCTION_LEN) return { kind: 'too_long', length: instruction.length };
  return { kind: 'task', instruction };
}
