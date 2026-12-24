import { useEffect, useRef, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { describeError, emergencyStop } from '../services/session';
import { notify } from './dialog';
import { Tap } from './Tap';
import { colors, font, radius } from './theme';
import { Water } from './Water';

export const STOP_DEEP = '#6d0b18';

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
      notify('STOP could not be delivered', describeError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Tap
      title="Emergency stop"
      onPress={() => void onPress()}
      look={({ pressed, hovered }) => [
        s.btn,
        wide ? s.wide : null,
        { opacity: hovered && !pressed ? 0.88 : 1, transform: [{ scale: pressed ? 0.98 : 1 }] },
      ]}
    >
      <Water color={colors.red} deep={STOP_DEEP} fill={1.3} period={4600} light={0.7} />
      <View style={{ zIndex: 1 }}>
        <Text style={s.text}>{busy ? 'Stopping…' : 'STOP'}</Text>
      </View>
    </Tap>
  );
}

const s = StyleSheet.create({
  btn: {
    height: 36,
    minWidth: 76,
    paddingHorizontal: 14,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: 'rgba(255, 190, 192, 0.35)',
    backgroundColor: STOP_DEEP,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
  wide: { height: 40, alignSelf: 'stretch' },
  text: { ...font.medium, color: '#fff', fontSize: 14, letterSpacing: 0.4 },
});
