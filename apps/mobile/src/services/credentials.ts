import { directAddresses, linkTarget, type LinkTarget } from './link/target';
import { deleteItem, getItem, setItem } from './secureStorage';

/** What pairing gives us. The secret leaves the device's storage only in request headers. */
export interface DeviceCredential {
  baseUrl: string;
  /** How to reach a PC over the built-in connection. Without it: https to baseUrl. */
  link?: LinkTarget;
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
      const l = v.link;
      const link = l && linkTarget({ ...l, direct: directAddresses(l.direct).join(',') });
      return {
        baseUrl: v.baseUrl,
        ...(link ? { link } : {}),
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

/** Whether this device keeps keys at all: a browser that blocks site data does not. */
export async function canKeepCredential(): Promise<boolean> {
  const probe = `${KEY}.check`;
  try {
    await setItem(probe, '1');
    await deleteItem(probe);
    return true;
  } catch {
    return false;
  }
}

export async function clearCredential(): Promise<void> {
  await deleteItem(KEY);
}

/** `Bearer <device_id>.<secret>` */
export function authHeader(c: Pick<DeviceCredential, 'deviceId' | 'secret'>): string {
  return `Bearer ${c.deviceId}.${c.secret}`;
}
