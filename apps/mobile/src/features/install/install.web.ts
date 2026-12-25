import { useSyncExternalStore } from 'react';

/**
 * How this browser can put JARVIS among the apps, without a file to download and so
 * without a warning about unknown apps:
 *   button  Chrome, Edge, Samsung Internet...: they offer it to the page, one tap
 *   share   iPhone and iPad: only a person can do it, in the Share menu
 */
export type InstallWay = 'button' | 'share' | null;

interface InstallEvent extends Event {
  prompt(): Promise<unknown>;
}

let offer: InstallEvent | null = null;
const listeners = new Set<() => void>();
const set = (to: InstallEvent | null) => {
  offer = to;
  listeners.forEach((l) => l());
};

// The browser says this once, soon after the page opened.
window.addEventListener('beforeinstallprompt', (e) => {
  e.preventDefault();
  set(e as InstallEvent);
});
window.addEventListener('appinstalled', () => set(null));

/** An iPad calls itself a Mac, but no Mac has a touch screen. */
export const isApple = (): boolean =>
  /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);

export const isInstalled = (): boolean =>
  window.matchMedia('(display-mode: standalone)').matches ||
  (navigator as { standalone?: boolean }).standalone === true;

const way = (): InstallWay => (isInstalled() ? null : offer ? 'button' : isApple() ? 'share' : null);

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};

export const useInstallWay = (): InstallWay => useSyncExternalStore(subscribe, way);

export async function askInstall(): Promise<void> {
  const now = offer;
  set(null); // works once; the browser sends a new one if the person said no
  await now?.prompt();
}
