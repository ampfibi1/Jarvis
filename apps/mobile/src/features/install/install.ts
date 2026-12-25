/** The Android app and the tests are installed already: only the browser version asks. */
export type InstallWay = 'button' | 'share' | null;
export const useInstallWay = (): InstallWay => null;
export const askInstall = (): Promise<void> => Promise.resolve();
/** Opened from its own icon, or on a computer: no advice about icons needed. */
export const isInstalled = (): boolean => true;
export const isApple = (): boolean => false;
