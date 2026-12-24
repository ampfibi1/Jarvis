import { Accelerometer } from 'expo-sensors';
import { Platform } from 'react-native';

import { feel, shaking } from './motion';

export { shaking };

/** iPhones count gravity the other way round than Android. */
const SIGN = Platform.OS === 'ios' ? -1 : 1;
let users = 0;
let stop: (() => void) | null = null;

/** The water leans when the phone is tilted and splashes when it is shaken. */
export function listenForShaking(): () => void {
  users++;
  if (users === 1) {
    let on = true;
    stop = () => {
      on = false;
    };
    void Accelerometer.isAvailableAsync()
      .then((there) => {
        if (!there || !on) return;
        Accelerometer.setUpdateInterval(50);
        const sub = Accelerometer.addListener(({ x }) => feel(x * SIGN));
        stop = () => sub.remove();
      })
      .catch(() => undefined);
  }
  return () => {
    users--;
    if (users > 0) return;
    stop?.();
    stop = null;
    feel(0);
  };
}
