import * as http from '../src/services/http';
import type { DeviceCredential } from '../src/services/credentials';
import { AgentRequestError } from '../src/services/agentClient';
import { currentCredential, endSession, refreshTasks, send, serverNow, startSession } from '../src/services/session';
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
    request = (type: string) => mockRequest(type);
  },
}));
jest.mock('../src/services/secureStorage', () => ({
  getItem: () => Promise.resolve(mockStored),
  setItem: (_k: string, v: string) => Promise.resolve(void (mockStored = v)),
  deleteItem: () => Promise.resolve(void (mockStored = null)),
}));
let mockStored: string | null = null;
const mockRequest = jest.fn();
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

it('follows the clock of the PC when it was corrected while connected', async () => {
  (http.listTasks as jest.Mock).mockResolvedValue([]);
  startSession(pc('pc'));
  const there = Date.now() - 6 * 3600_000;
  const refused = { type: 'error', ts: new Date(there).toISOString(), payload: { code: 'CLOCK_SKEW', message: '' } };
  const sentAt: number[] = [];
  mockRequest.mockImplementation(() => {
    sentAt.push(serverNow());
    if (sentAt.length > 1) return Promise.resolve({ type: 'status' });
    return Promise.reject(new AgentRequestError('CLOCK_SKEW', '', refused as never));
  });
  // It was refused, so nothing was done, and sending it again is safe.
  await expect(send('control.take', {})).resolves.toEqual({ type: 'status' });
  expect(Math.abs(sentAt[1]! - there)).toBeLessThan(2000);

  mockRequest.mockReset().mockRejectedValue(new AgentRequestError('EXPIRED', '', refused as never));
  await expect(send('control.take', {})).rejects.toThrow();
  expect(mockRequest).toHaveBeenCalledTimes(2); // not for ever
  endSession();
});

describe('two tabs of one browser', () => {
  const removed = () => Promise.reject(new http.HttpError(401, 'UNAUTHORIZED', ''));

  it('a tab with an old key does not delete the new one', async () => {
    (http.listTasks as jest.Mock).mockImplementation(removed);
    mockStored = JSON.stringify(pc('again')); // paired again in the other tab
    startSession(pc('removed'));
    (http.listTasks as jest.Mock).mockResolvedValue([]);
    await new Promise((done) => setTimeout(done, 10));
    expect(JSON.parse(mockStored!).deviceId).toBe('again');
    expect(currentCredential()?.deviceId).toBe('again');
    endSession();
  });

  it('a removed device is still forgotten', async () => {
    (http.listTasks as jest.Mock).mockImplementation(removed);
    mockStored = JSON.stringify(pc('removed'));
    startSession(pc('removed'));
    await new Promise((done) => setTimeout(done, 10));
    expect(mockStored).toBeNull();
    expect(currentCredential()).toBeNull();
  });
});
