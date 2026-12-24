import { useState } from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';

import { describeError, emergencyStop } from '../services/session';
import { notify } from './dialog';
import { colors } from './theme';

/** Always-visible red emergency stop. One tap, no confirmation. */
export function StopButton({ compact }: { compact?: boolean }) {
  const [busy, setBusy] = useState(false);
  const onPress = async () => {
    setBusy(true);
    try {
      await emergencyStop();
    } catch (e) {
      notify('STOP could not be delivered', describeError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel="Emergency stop"
      onPress={onPress}
      style={({ pressed }) => [
        s.btn,
        compact ? s.compact : null,
        { backgroundColor: pressed || busy ? colors.redDark : colors.red },
      ]}
    >
      <Text style={[s.text, compact ? { fontSize: 15 } : null]}>{busy ? 'STOPPING…' : 'STOP'}</Text>
    </Pressable>
  );
}

const s = StyleSheet.create({
  btn: {
    borderRadius: 14,
    paddingVertical: 16,
    alignItems: 'center',
  },
  compact: { paddingVertical: 8, paddingHorizontal: 14, borderRadius: 999 },
  text: { color: '#fff', fontSize: 22, fontWeight: '800', letterSpacing: 2 },
});
