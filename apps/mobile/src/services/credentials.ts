import { deleteItem, getItem, setItem } from './secureStorage';

/** What pairing gives us. The secret leaves the device's storage only in request headers. */
export interface DeviceCredential {
  baseUrl: string;
  deviceId: string;
  secret: string;
  agentName: string;
  deviceName: string;
}

const KEY = 'jarvis.device_credential.v1';

export async function loadCredential(): Promise<DeviceCredential | null> {
  const raw = await getItem(KEY);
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
  await setItem(KEY, JSON.stringify(c));
}

export async function clearCredential(): Promise<void> {
  await deleteItem(KEY);
}

/** `Bearer <device_id>.<secret>` */
export function authHeader(c: Pick<DeviceCredential, 'deviceId' | 'secret'>): string {
  return `Bearer ${c.deviceId}.${c.secret}`;
}
