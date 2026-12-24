import { StyleSheet, Text, View } from 'react-native';

import { useAppState } from '../state/store';
import { colors } from './theme';

const LABEL = {
  idle: 'Not connected',
  connecting: 'Connecting…',
  online: 'Online',
  reconnecting: 'Reconnecting…',
  offline: 'Offline',
} as const;

export function ConnectionBadge() {
  const conn = useAppState((s) => s.connection);
  const owner = useAppState((s) => s.controlOwner);
  const stopped = useAppState((s) => s.status?.state === 'stopped');
  const dot =
    conn === 'online' ? colors.green : conn === 'offline' || conn === 'idle' ? colors.red : colors.amber;
  return (
    <View style={st.row}>
      <View style={[st.dot, { backgroundColor: dot }]} />
      <Text style={st.text}>{LABEL[conn]}</Text>
      {conn === 'online' && owner ? (
        <Text style={[st.pill, owner === 'human' ? st.human : st.ai]}>
          {owner === 'human' ? 'Control: You' : 'Control: AI'}
        </Text>
      ) : null}
      {stopped ? <Text style={[st.pill, st.stopped]}>STOPPED</Text> : null}
    </View>
  );
}

const st = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
  dot: { width: 10, height: 10, borderRadius: 5 },
  text: { color: colors.text, fontSize: 14 },
  pill: {
    fontSize: 13,
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 8,
    overflow: 'hidden',
    color: colors.onAccent,
    fontWeight: '600',
  },
  ai: { backgroundColor: colors.accent },
  human: { backgroundColor: colors.amber },
  stopped: { backgroundColor: colors.red, color: '#fff' },
});
