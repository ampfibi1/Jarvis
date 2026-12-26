import { StyleSheet, Text, View } from 'react-native';

import { TASK_TONE, stateLabel } from '../features/tasks/format';
import { useHandedAway } from '../features/handover';
import { currentCredential, describeError, reconnectNow, send } from '../services/session';
import { isTerminal } from '../state/reducer';
import { useAppState } from '../state/store';
import { Badge, Button, Dot, TONE, type Tone } from './components';
import { notify } from './dialog';
import { FadeIn } from './FadeIn';
import { colors, radius, space, type } from './theme';
import { t } from '../i18n/language';

export type HeroTone = Extract<Tone, 'ok' | 'busy' | 'warn' | 'bad'>;

/** How JARVIS is, from the connection and agent state (pure, tested). */
export function heroText(
  conn: string,
  stopped: boolean,
  working: boolean,
  handedTo: string | null = null,
): { title: string; detail: string; tone: HeroTone } {
  if (conn === 'online') {
    if (stopped) return { title: t('Stopped'), detail: t('Nothing runs until you resume.'), tone: 'bad' };
    if (handedTo) {
      return {
        title: t('Handed over to {name}', { name: handedTo }),
        detail: t('Only that phone uses JARVIS now. STOP works from here too.'),
        tone: 'warn',
      };
    }
    if (working) return { title: t('Working…'), detail: t('Doing your task on the PC.'), tone: 'busy' };
    return { title: t('Ready'), detail: t('Tap the button and say what to do.'), tone: 'ok' };
  }
  if (conn === 'connecting' || conn === 'reconnecting') {
    return { title: t('Connecting…'), detail: t('Reaching your PC.'), tone: 'warn' };
  }
  return {
    title: t("Can't reach your PC"),
    detail: t('Check that the PC is on, JARVIS runs there, and both have internet or share a Wi-Fi.'),
    tone: 'bad',
  };
}

export function useAgentState() {
  const conn = useAppState((s) => s.connection);
  const stopped = useAppState((s) => s.status?.state === 'stopped');
  const state = useAppState((s) => {
    const known = s.status?.active_task;
    const task = (s.currentTaskId && s.tasks[s.currentTaskId]) || (known && (s.tasks[known.task_id] ?? known));
    return task && !isTerminal(task) ? task.state : null;
  });
  const working = state !== null;
  const inControl = useAppState((s) => s.connection === 'online' && s.controlOwner === 'human');
  const handedTo = useHandedAway();
  const chosen = useAppState((s) => Boolean(s.status?.handed_to)) && !handedTo;
  const fullAccess = useAppState((s) => s.connection === 'online' && s.status?.full_access === true);
  const text = heroText(conn, stopped, working, handedTo);
  return {
    ...text,
    // It waits for you, so it is not working.
    ...(text.tone === 'busy' && state && TASK_TONE[state] === 'warn'
      ? { title: stateLabel(state), tone: 'warn' as const }
      : {}),
    pc: currentCredential()?.agentName ?? t('Your PC'),
    online: conn === 'online',
    offline: conn === 'offline' || conn === 'idle',
    stopped,
    working,
    inControl,
    handedTo,
    chosen,
    fullAccess,
  };
}

export function resumeAgent(): void {
  void send('resume', {}).catch((e) => notify(t('Could not resume'), describeError(e)));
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
      {/* There is room for one: the one that matters most. */}
      {s.inControl ? (
        <Badge tone="warn">{t('You have control')}</Badge>
      ) : s.fullAccess ? (
        <Badge tone="warn">{t('Full access')}</Badge>
      ) : s.online && s.chosen ? (
        <Badge tone="ok">{t('Only this phone')}</Badge>
      ) : null}
    </View>
  );
}

/** Only when something needs you: not reachable, or stopped. */
export function StatusHero() {
  const s = useAgentState();
  if (s.online && !s.stopped && !s.handedTo) return null;
  return (
    <FadeIn style={[st.notice, { backgroundColor: TONE[s.tone].soft }]}>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={type.heading}>{s.title}</Text>
        <Text style={type.secondary}>{s.detail}</Text>
      </View>
      {s.offline ? <Button title={t('Try again')} variant="secondary" small onPress={reconnectNow} /> : null}
      {s.online && s.stopped ? <Button title={t('Resume JARVIS')} small onPress={resumeAgent} /> : null}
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
