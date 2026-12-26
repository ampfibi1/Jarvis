import { currentCredential } from '../services/session';
import { useAppState } from '../state/store';

/**
 * On the PC one phone can be chosen that alone uses JARVIS. The name of that phone while it
 * is another one than this; null while this one may use the PC.
 */
export function useHandedAway(): string | null {
  return useAppState((s) => {
    const phone = s.status?.handed_to;
    return phone && phone.device_id !== currentCredential()?.deviceId ? phone.name : null;
  });
}
