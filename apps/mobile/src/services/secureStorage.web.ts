/**
 * Browsers have no keychain, so the pairing key lives in this site's storage.
 * Only pages served by the PC itself can read it, and the PC's Content-Security-
 * Policy lets no other script run there. It can be removed on the PC at any time.
 */
export async function getItem(key: string): Promise<string | null> {
  return window.localStorage.getItem(key);
}

export async function setItem(key: string, value: string): Promise<void> {
  window.localStorage.setItem(key, value);
}

export async function deleteItem(key: string): Promise<void> {
  window.localStorage.removeItem(key);
}
