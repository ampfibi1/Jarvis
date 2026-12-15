import * as SecureStore from 'expo-secure-store';

/** What pairing gives us. The secret never leaves SecureStore except in the Authorization header. */
export interface DeviceCredential {
  baseUrl: string;
  deviceId: string;
  secret: string;
  agentName: string;
  deviceName: string;
}

const KEY = 'jarvis.device_credential.v1';

const OPTS: SecureStore.SecureStoreOptions = {
  // Keystore-backed on Android; on iOS only readable while unlocked, never synced.
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

export async function loadCredential(): Promise<DeviceCredential | null> {
  const raw = await SecureStore.getItemAsync(KEY, OPTS);
  if (!raw) return null;
  try {
    const v = JSON.parse(raw) as Partial<DeviceCredential>;
    if (
      typeof v.baseUrl === 'string' &&
      typeof v.deviceId === 'string' &&
      typeof v.secret === 'string'
    ) {
      return {
        baseUrl: v.baseUrl,
        deviceId: v.deviceId,
        secret: v.secret,
        agentName: v.agentName ?? 'JARVIS',
        deviceName: v.deviceName ?? '',
      };
    }
  } catch {
    /* fall through */
  }
  return null;
}

export async function saveCredential(c: DeviceCredential): Promise<void> {
  await SecureStore.setItemAsync(KEY, JSON.stringify(c), OPTS);
}

export async function clearCredential(): Promise<void> {
  await SecureStore.deleteItemAsync(KEY, OPTS);
}

/** `Bearer <device_id>.<secret>` */
export function authHeader(c: Pick<DeviceCredential, 'deviceId' | 'secret'>): string {
  return `Bearer ${c.deviceId}.${c.secret}`;
}
