import { useEffect, useRef, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { describeError, emergencyStop } from '../services/session';
import { notify } from './dialog';
import { Tap } from './Tap';
import { font } from './theme';
import { ON_WATER, Water } from './Water';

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
  const [hits, setHits] = useState(0);
  const onPress = async () => {
    setBusy(true);
    setHits((n) => n + 1);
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
      <Water colour="red" spill={wide ? 20 : 14} hits={hits} always={wide} />
      <View style={{ zIndex: 1 }}>
        <Text style={s.text}>{busy ? 'Stopping…' : 'STOP'}</Text>
      </View>
    </Tap>
  );
}

const s = StyleSheet.create({
  btn: {
    height: 38,
    minWidth: 92,
    paddingHorizontal: 20,
    alignItems: 'center',
    justifyContent: 'center',
  },
  wide: { height: 44, alignSelf: 'stretch' },
  text: { ...font.medium, ...ON_WATER, color: '#fff', fontSize: 14, letterSpacing: 0.4 },
});
