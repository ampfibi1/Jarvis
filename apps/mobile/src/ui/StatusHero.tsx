import { Pressable, StyleSheet, Text, View } from 'react-native';

import { currentCredential, reconnectNow } from '../services/session';
import { isTerminal } from '../state/reducer';
import { useAppState } from '../state/store';
import { colors, radius, space } from './theme';

export type HeroTone = 'ok' | 'busy' | 'warn' | 'bad';

/** What the top card says, from the connection and agent state (pure, tested). */
export function heroText(
  conn: string,
  stopped: boolean,
  working: boolean,
): { title: string; detail: string; tone: HeroTone } {
  if (conn === 'online') {
    if (stopped) return { title: 'Stopped', detail: 'Nothing runs until you resume.', tone: 'bad' };
    if (working) return { title: 'Working…', detail: 'Doing your task on the PC.', tone: 'busy' };
    return { title: 'Ready', detail: 'Tap the button and say what to do.', tone: 'ok' };
  }
  if (conn === 'connecting' || conn === 'reconnecting') {
    return { title: 'Connecting…', detail: 'Reaching your PC.', tone: 'warn' };
  }
  return {
    title: "Can't reach your PC",
    detail: 'Check that Tailscale says Connected on this device and JARVIS is open on the PC.',
    tone: 'bad',
  };
}

const TONE = { ok: colors.green, busy: colors.amber, warn: colors.amber, bad: colors.red };

export function StatusHero() {
  const conn = useAppState((s) => s.connection);
  const stopped = useAppState((s) => s.status?.state === 'stopped');
  const working = useAppState((s) => {
    const t = s.status?.active_task;
    return Boolean(t && !isTerminal(s.tasks[t.task_id] ?? t));
  });
  const owner = useAppState((s) => s.controlOwner);
  const pc = currentCredential()?.agentName ?? 'your PC';
  const { title, detail, tone } = heroText(conn, stopped, working);
  const offline = conn === 'offline' || conn === 'idle';
  return (
    <View style={[st.card, { borderColor: TONE[tone] }]}>
      <View style={st.row}>
        <View style={[st.dot, { backgroundColor: TONE[tone] }]} />
        <Text style={st.pc} numberOfLines={1}>
          {pc}
        </Text>
        {conn === 'online' && owner === 'human' ? <Text style={st.pill}>You have control</Text> : null}
      </View>
      <Text style={st.title}>{title}</Text>
      <Text style={st.detail}>{detail}</Text>
      {offline ? (
        <Pressable accessibilityRole="button" onPress={reconnectNow} style={st.retry}>
          <Text style={st.retryText}>Try again</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const st = StyleSheet.create({
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.lg,
    borderWidth: 1,
    padding: space.lg,
    gap: 4,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  dot: { width: 10, height: 10, borderRadius: 5 },
  pc: { color: colors.muted, fontSize: 13, flexShrink: 1 },
  pill: {
    color: colors.onAccent,
    backgroundColor: colors.amber,
    fontWeight: '600',
    fontSize: 13,
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 8,
    overflow: 'hidden',
  },
  title: { color: colors.text, fontSize: 24, fontWeight: '700', marginTop: 2 },
  detail: { color: colors.muted, fontSize: 14 },
  retry: {
    alignSelf: 'flex-start',
    marginTop: space.sm,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.cardHi,
    paddingVertical: 11,
    paddingHorizontal: 14,
  },
  retryText: { color: colors.text, fontWeight: '600' },
});
