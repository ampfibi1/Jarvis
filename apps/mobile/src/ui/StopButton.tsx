import { useEffect, useRef, useState } from 'react';
import { StyleSheet, Text } from 'react-native';

import { describeError, emergencyStop } from '../services/session';
import { notify } from './dialog';
import { Icon } from './Icon';
import { Tap } from './Tap';
import { colors, font, radius } from './theme';
import { isRtl, t } from '../i18n/language';

/** What else has to end when STOP is pressed anywhere, such as a conversation. */
const alsoStop = new Set<() => void>();
export function useOnStop(fn: () => void): void {
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => {
    const run = () => latest.current();
    alsoStop.add(run);
    return () => {
      alsoStop.delete(run);
    };
  }, []);
}

/** Always-visible red emergency stop. One tap, no confirmation. */
export function StopButton({ wide }: { wide?: boolean }) {
  const [busy, setBusy] = useState(false);
  const onPress = async () => {
    setBusy(true);
    for (const fn of alsoStop) fn();
    try {
      await emergencyStop();
    } catch (e) {
      notify(t('STOP could not be delivered'), describeError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Tap
      title={t('Emergency stop')}
      onPress={() => void onPress()}
      look={({ pressed, hovered }) => [
        s.btn,
        wide ? s.wide : null,
        { backgroundColor: hovered || pressed ? colors.redHover : colors.red, transform: [{ scale: pressed ? 0.98 : 1 }] },
      ]}
    >
      <Icon name="stop" size={16} color="#fff" />
      <Text style={[s.text, isRtl() ? { letterSpacing: 0 } : null]}>{busy ? t('Stopping…') : t('STOP')}</Text>
    </Tap>
  );
}

const s = StyleSheet.create({
  btn: {
    height: 38,
    minWidth: 92,
    paddingHorizontal: 14,
    flexDirection: 'row',
    gap: 8,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  wide: { height: 44, alignSelf: 'stretch' },
  text: { ...font.medium, color: '#fff', fontSize: 14, letterSpacing: 0.4 },
});
