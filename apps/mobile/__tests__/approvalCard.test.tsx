import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import { ApprovalCard } from '../src/features/approvals/ApprovalCard';
import type { Approval } from '../src/protocol/types';
import { approval, TASK_ID } from './helpers/fixtures';

const mockRespond = jest.fn((..._args: string[]) => Promise.resolve());
jest.mock('../src/services/session', () => ({
  clockOffset: () => 0,
  describeError: String,
  respondApproval: (...a: string[]) => mockRespond(...a),
}));

let root: ReturnType<typeof createRoot>;
const textOf = (n: TestInstance | string): string => (typeof n === 'string' ? n : n.children.map(textOf).join(''));
const screen = () => textOf(root.container);
const buttons = () =>
  root.container.queryAll((i) => typeof i.props.onClick === 'function').map((i) => String(i.props.accessibilityLabel));
const press = (title: string) => {
  const hit = root.container.queryAll((i) => typeof i.props.onClick === 'function' && i.props.accessibilityLabel === title);
  return act(async () => hit[0]!.props.onClick({ stopPropagation: () => undefined }));
};
const calculator = { kind: 'app', name: 'Calculator', opens: false } as const;

async function show(scope: Approval['scope']) {
  const a = approval({ scope, expires_at: new Date(Date.now() + 60_000).toISOString() });
  root = createRoot();
  await act(async () => root.render(createElement(ApprovalCard, { approval: a })));
}
afterEach(async () => {
  await act(async () => root.unmount());
  jest.clearAllMocks();
});

it.each([
  [calculator, 'Let JARVIS work in Calculator for this task?'],
  [{ kind: 'website', name: 'shop.example', opens: false }, 'Let JARVIS work on shop.example for this task?'],
  [{ kind: 'app', name: 'Word', opens: true }, 'Let JARVIS open Word and work in it for this task?'],
] as const)('asks in plain words: %o', async (scope, question) => {
  await show(scope);
  expect(screen()).toContain(question);
  expect(screen()).toContain('It still asks before it sends, deletes or pays');
});

it.each([
  ['OK', 'approve_task'],
  ['Only this step', 'approve'],
  ['No', 'reject'],
])('"%s" answers %s', async (button, decision) => {
  await show(calculator);
  await press(button);
  expect(mockRespond).toHaveBeenCalledWith('appr-1', TASK_ID, decision, 'sha256:abc');
});

it('says what comes first, and shows exactly what on request', async () => {
  await show(calculator);
  expect(screen()).toContain('First: Type the message into ChatGPT');
  expect(screen()).not.toContain('keyboard_type');
  await press('Show details');
  expect(screen()).toContain('keyboard_type');
});

it.each([[null], [undefined]])('a risky step, or an older PC, offers only this step (scope: %s)', async (scope) => {
  await show(scope);
  expect(screen()).toContain('keyboard_type');
  expect(buttons()).toEqual(['Reject', 'Approve']);
  await press('Approve');
  expect(mockRespond).toHaveBeenCalledWith('appr-1', TASK_ID, 'approve', 'sha256:abc');
});
