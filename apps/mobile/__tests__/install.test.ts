type Listener = (e: unknown) => void;
const listeners: Record<string, Listener> = {};
let standalone = false;
let mockAgent = '';
let touch = 0;
jest.mock('react', () => ({
  ...jest.requireActual<object>('react'),
  useSyncExternalStore: (_s: unknown, get: () => unknown) => get(),
}));

function load() {
  Object.assign(globalThis, {
    window: {
      addEventListener: (name: string, l: Listener) => (listeners[name] = l),
      matchMedia: () => ({ matches: standalone }),
    },
  });
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: { userAgent: mockAgent, maxTouchPoints: touch },
  });
  let mod!: typeof import('../src/features/install/install.web');
  jest.isolateModules(() => {
    mod = require('../src/features/install/install.web');
  });
  return mod;
}

it('offers the button only while the browser has an offer, and uses it once', async () => {
  mockAgent = 'Mozilla/5.0 (Linux; Android 15) Chrome/143';
  const m = load();
  expect(m.useInstallWay()).toBeNull();
  const prompt = jest.fn(() => Promise.resolve());
  const preventDefault = jest.fn();
  listeners.beforeinstallprompt?.({ preventDefault, prompt });
  expect(preventDefault).toHaveBeenCalled();
  expect(m.useInstallWay()).toBe('button');
  await m.askInstall();
  await m.askInstall();
  expect(prompt).toHaveBeenCalledTimes(1);
  expect(m.useInstallWay()).toBeNull();
});

it('tells iPhones and iPads about the Share menu, but not Macs and not the installed app', () => {
  mockAgent = 'Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X)';
  expect(load().useInstallWay()).toBe('share');
  mockAgent = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari';
  expect(load().useInstallWay()).toBeNull();
  touch = 5; // an iPad calls itself a Mac
  expect(load().useInstallWay()).toBe('share');
  standalone = true;
  expect(load().useInstallWay()).toBeNull();
});
