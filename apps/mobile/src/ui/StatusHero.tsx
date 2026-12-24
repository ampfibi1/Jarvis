import { StyleSheet, Text, View } from 'react-native';

import { TASK_STATE_LABEL, TASK_TONE } from '../features/tasks/format';
import { currentCredential, describeError, reconnectNow, send } from '../services/session';
import { isTerminal } from '../state/reducer';
import { useAppState } from '../state/store';
import { Badge, Button, Dot, TONE, type Tone } from './components';
import { notify } from './dialog';
import { FadeIn } from './FadeIn';
import { colors, radius, space, type } from './theme';

export type HeroTone = Extract<Tone, 'ok' | 'busy' | 'warn' | 'bad'>;

/** How JARVIS is, from the connection and agent state (pure, tested). */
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
    detail: 'Check that the PC is on, JARVIS runs there, and both have internet or share a Wi-Fi.',
    tone: 'bad',
  };
}

export function useAgentState() {
  const conn = useAppState((s) => s.connection);
  const stopped = useAppState((s) => s.status?.state === 'stopped');
  const state = useAppState((s) => {
    const known = s.status?.active_task;
    const t = (s.currentTaskId && s.tasks[s.currentTaskId]) || (known && (s.tasks[known.task_id] ?? known));
    return t && !isTerminal(t) ? t.state : null;
  });
  const working = state !== null;
  const inControl = useAppState((s) => s.connection === 'online' && s.controlOwner === 'human');
  const text = heroText(conn, stopped, working);
  return {
    ...text,
    // It waits for you, so it is not working.
    ...(text.tone === 'busy' && state && TASK_TONE[state] === 'warn'
      ? { title: TASK_STATE_LABEL[state], tone: 'warn' as const }
      : {}),
    pc: currentCredential()?.agentName ?? 'Your PC',
    online: conn === 'online',
    offline: conn === 'offline' || conn === 'idle',
    stopped,
    working,
    inControl,
  };
}

export function resumeAgent(): void {
  void send('resume', {}).catch((e) => notify('Could not resume', describeError(e)));
}

/** One quiet line: the dot, the PC, how it is. */
export function StatusLine({ name = true }: { name?: boolean }) {
  const s = useAgentState();
  return (
    <View style={st.line} accessibilityLiveRegion="polite">
      <Dot tone={s.tone} />
      <Text style={[type.small, { flexShrink: 1 }]} numberOfLines={1}>
        {name ? <Text style={{ color: colors.secondary }}>{s.pc}  </Text> : null}
        {s.title}
      </Text>
      {s.inControl ? <Badge tone="warn">You have control</Badge> : null}
    </View>
  );
}

/** Only when something needs you: not reachable, or stopped. */
export function StatusHero() {
  const s = useAgentState();
  if (s.online && !s.stopped) return null;
  return (
    <FadeIn style={[st.notice, { backgroundColor: TONE[s.tone].soft }]}>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={type.heading}>{s.title}</Text>
        <Text style={type.secondary}>{s.detail}</Text>
      </View>
      {s.offline ? <Button title="Try again" variant="secondary" small onPress={reconnectNow} /> : null}
      {s.online && s.stopped ? <Button title="Resume JARVIS" small onPress={resumeAgent} /> : null}
    </FadeIn>
  );
}

const st = StyleSheet.create({
  line: { flexDirection: 'row', alignItems: 'center', gap: space.sm, minHeight: 20 },
  notice: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.lg,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: space.lg,
  },
});
