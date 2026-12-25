import * as http from '../src/services/http';
import type { DeviceCredential } from '../src/services/credentials';
import { endSession, refreshTasks, startSession } from '../src/services/session';
import { store } from '../src/state/store';
import type { Task } from '../src/protocol/types';
import { task } from './helpers/fixtures';

jest.mock('../src/services/http', () => ({
  ...jest.requireActual<object>('../src/services/http'),
  listTasks: jest.fn(),
  listRoutines: jest.fn(() => Promise.resolve([])),
}));
jest.mock('../src/services/agentClient', () => ({
  ...jest.requireActual<object>('../src/services/agentClient'),
  AgentClient: class {
    onStateChange = (f: (s: string) => void) => {
      mockState = f;
      return () => undefined;
    };
    onEvent = () => () => undefined;
    start = () => undefined;
    stop = () => undefined;
  },
}));
let mockState: (s: string) => void = () => undefined;

const pc = (name: string): DeviceCredential => ({
  baseUrl: `https://${name}.example`,
  deviceId: name,
  secret: 's',
  agentName: name,
  deviceName: 'Pixel',
});

it('does not show the tasks of the PC before, when its answer comes late', async () => {
  const answers: Array<(t: Task[]) => void> = [];
  (http.listTasks as jest.Mock).mockImplementation(() => new Promise((done) => answers.push(done)));
  startSession(pc('old')); // asks for the list
  mockState('offline'); // asks whether it is still paired
  const list = refreshTasks();
  expect(answers).toHaveLength(3);
  startSession(pc('new'));
  for (const answer of answers.slice(0, 3)) answer([task({ instruction: 'only on the old PC' })]);
  await list;
  await new Promise((done) => setTimeout(done, 0));
  expect(store.getState().taskOrder).toEqual([]);

  answers[3]!([task({ instruction: 'on the new one' })]);
  await new Promise((done) => setTimeout(done, 0));
  expect(store.getState().taskOrder).toHaveLength(1);
  endSession();
});
