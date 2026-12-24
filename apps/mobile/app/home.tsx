import { useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import {
  Image,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { ApprovalCard } from '../src/features/approvals/ApprovalCard';
import { RoutineRow } from '../src/features/routines/RoutineRow';
import { SaveRoutine } from '../src/features/routines/SaveRoutine';
import { useLiveScreen } from '../src/features/screen/useLiveScreen';
import { canResume } from '../src/features/tasks/format';
import { decideSubmission } from '../src/features/tasks/submit';
import { useConversation, type TalkPhase } from '../src/features/voice/useConversation';
import { MAX_ANSWER_LEN, MAX_INSTRUCTION_LEN } from '../src/protocol/types';
import {
  answerTask,
  describeError,
  emergencyStop,
  send,
  submitTask,
  taskCommand,
} from '../src/services/session';
import { useAppState } from '../src/state/store';
import { Button, ErrorText, Input, styles } from '../src/ui/components';
import { Glass } from '../src/ui/Glass';
import { Icon } from '../src/ui/Icon';
import { StatusHero } from '../src/ui/StatusHero';
import { colors, radius, space } from '../src/ui/theme';
import { GlassBall, Water } from '../src/ui/Water';

/** The water in the talk button tells what JARVIS is doing: how high, how fast, which colour. */
const ORB: Record<TalkPhase, { label: string; color: string; fill: number; period: number }> = {
  off: { label: 'Tap to talk', color: colors.accent, fill: 0.5, period: 5200 },
  listening: { label: 'Listening…', color: colors.accent, fill: 0.54, period: 2600 },
  hearing: { label: 'Hearing you…', color: colors.green, fill: 0.58, period: 1500 },
  thinking: { label: 'Understanding…', color: colors.accent, fill: 0.62, period: 1300 },
  working: { label: 'Working on it…', color: colors.accent, fill: 0.7, period: 1800 },
  approval: { label: 'Needs your OK', color: colors.amber, fill: 0.7, period: 3600 },
  speaking: { label: 'Speaking…', color: colors.green, fill: 0.62, period: 2200 },
};

const ORB_SIZE = 92;
const STOP_SIZE = 64;
const STOP_DEEP = '#6d0b18';

const TASK_ENDED: Partial<Record<string, string>> = {
  completed: 'Done.',
  failed: 'That did not work.',
  cancelled: 'Cancelled.',
};

/**
 * Home: the PC's screen live, a hands-free conversation with JARVIS, STOP.
 * The agent's individual steps are not shown here (Task details has them).
 */
export default function HomeScreen() {
  const router = useRouter();
  const online = useAppState((s) => s.connection === 'online');
  const stopped = useAppState((s) => s.status?.state === 'stopped');
  const shot = useAppState((s) => s.screenshot);
  const current = useAppState((s) => (s.currentTaskId ? s.tasks[s.currentTaskId] : undefined));
  const approvalsMap = useAppState((s) => s.approvals);
  const approvals = useMemo(() => Object.values(approvalsMap), [approvalsMap]);

  const talk = useConversation();
  useLiveScreen(online);

  const [typing, setTyping] = useState(false);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const running = current && !['completed', 'failed', 'cancelled'].includes(current.state);
  const asking = running && current.state === 'needs_user_input';
  const paused = running && canResume(current.state);
  const step = running ? [...current.steps].reverse().find((s) => s.state === 'running') : undefined;

  // Spoken commands get their answer through talk.reply.
  const typedResult =
    current && !running && !talk.reply && current.source === 'text'
      ? current.message ?? TASK_ENDED[current.state]
      : null;

  const onSendTyped = async () => {
    setError(null);
    const d = decideSubmission(text);
    if (d.kind === 'empty') return;
    if (d.kind === 'stop') {
      await emergencyStop().catch((e) => setError(describeError(e)));
      setText('');
      return;
    }
    if (d.kind === 'too_long') {
      setError(`Too long (${d.length}/${MAX_INSTRUCTION_LEN} characters).`);
      return;
    }
    setBusy(true);
    try {
      // While JARVIS waits for an answer, what you type is that answer.
      if (asking) await answerTask(current.task_id, d.instruction.slice(0, MAX_ANSWER_LEN));
      else await submitTask(d.instruction, 'text', null);
      setText('');
      setTyping(false);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  const onTask = (type: 'task.resume' | 'task.cancel') => {
    if (!current) return;
    setError(null);
    void taskCommand(type, current.task_id).catch((e) => setError(describeError(e)));
  };

  const orb = ORB[talk.phase];
  // A typed task moves the water too.
  const water = running && talk.phase === 'off' ? (approvals.length ? ORB.approval : ORB.working) : orb;

  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={[styles.content, { paddingBottom: 8 }]} keyboardShouldPersistTaps="handled">
        {online && !stopped ? null : <StatusHero />}
        {stopped && online ? (
          <Button
            title="Resume JARVIS"
            variant="success"
            onPress={() => void send('resume', {}).catch((e) => setError(describeError(e)))}
          />
        ) : null}

        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Open remote control"
          onPress={() => router.push('/screen')}
          style={st.screen}
        >
          {shot ? (
            <Image
              source={{ uri: `data:${shot.mime};base64,${shot.image_base64}` }}
              style={{ width: '100%', aspectRatio: shot.width / shot.height }}
              resizeMode="contain"
              fadeDuration={0}
            />
          ) : (
            <View style={[st.placeholder]}>
              <Text style={st.muted}>{online ? 'Loading your PC screen…' : 'PC screen appears here'}</Text>
            </View>
          )}
          <Glass style={st.screenTag}>
            <Icon name="pointer" size={15} />
            <Text style={st.screenTagText}>Tap to control</Text>
          </Glass>
        </Pressable>

        {approvals.map((a) => (
          <ApprovalCard key={a.approval_id} approval={a} />
        ))}

        <View style={st.chat}>
          {talk.heard ? (
            <Text style={st.you} numberOfLines={3}>
              <Text style={st.who}>You  </Text>
              {talk.heard}
            </Text>
          ) : null}
          {running ? (
            <View style={st.statusRow}>
              <Icon name={asking ? 'question' : paused ? 'pause' : 'clock'} size={18} color={colors.amber} />
              <Text style={st.status} numberOfLines={asking ? 6 : 2}>
                {asking
                  ? current.question ?? 'JARVIS needs an answer.'
                  : paused
                    ? current.message ?? 'Paused.'
                    : step?.description ?? 'Working on it…'}
              </Text>
            </View>
          ) : null}
          {paused || asking ? (
            <View style={styles.row}>
              {paused ? (
                <Button title="Resume" style={{ flex: 1 }} onPress={() => onTask('task.resume')} />
              ) : (
                <Button title="Type an answer" style={{ flex: 1 }} onPress={() => setTyping(true)} />
              )}
              <Button
                title="Cancel task"
                variant="secondary"
                style={{ flex: 1 }}
                onPress={() => onTask('task.cancel')}
              />
            </View>
          ) : null}
          {talk.reply ? (
            <Text style={st.jarvis} numberOfLines={4}>
              <Text style={st.who}>JARVIS  </Text>
              {talk.reply}
            </Text>
          ) : null}
          {typedResult ? (
            <Text style={st.jarvis} numberOfLines={4}>
              <Text style={st.who}>JARVIS  </Text>
              {typedResult}
            </Text>
          ) : null}
          {!talk.heard && !talk.reply && !running && !typedResult ? (
            <Text style={st.muted}>
              Tap the button and talk in your own language, for example "open Chrome and search
              today's weather". JARVIS does it on your PC and answers in the same language.
            </Text>
          ) : null}
          {current && !running ? <SaveRoutine key={current.task_id} task={current} /> : null}
          <ErrorText>{error ?? talk.error}</ErrorText>
        </View>

        {running || stopped || !online ? null : <RoutineRow onError={setError} />}

        {typing ? (
          <View style={{ gap: space.sm }}>
            <Input
              value={text}
              onChangeText={setText}
              placeholder={asking ? 'Type your answer…' : 'Type an instruction…'}
              multiline
              autoFocus
              maxLength={MAX_INSTRUCTION_LEN}
              // On a keyboard Enter sends and Shift+Enter starts a new line.
              blurOnSubmit={Platform.OS === 'web'}
              onSubmitEditing={() => {
                if (Platform.OS === 'web' && online && !busy) void onSendTyped();
              }}
            />
            <Button title="Send to PC" busy={busy} disabled={!text.trim() || !online} onPress={() => void onSendTyped()} />
          </View>
        ) : null}
      </ScrollView>

      <Glass style={st.dock}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Type instead"
          onPress={() => setTyping((t) => !t)}
          style={({ pressed }) => [st.side, { opacity: pressed ? 0.6 : 1 }]}
        >
          <Icon name="keyboard" size={24} />
        </Pressable>
        <View style={{ alignItems: 'center', gap: 6 }}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={talk.active ? 'End conversation' : 'Talk to JARVIS'}
            disabled={!online}
            onPress={() => void (talk.active ? talk.end() : talk.start())}
            style={({ pressed }) => [
              st.orb,
              { opacity: !online ? 0.4 : pressed ? 0.8 : 1 },
            ]}
          >
            <Water color={water.color} fill={water.fill} period={water.period} level={talk.level} />
            <GlassBall size={ORB_SIZE} />
            <View style={{ zIndex: 1 }}>
              <Icon name={talk.phase === 'speaking' ? 'sound' : 'mic'} size={32} color="#fff" />
            </View>
          </Pressable>
          <Text style={st.orbLabel} accessibilityLiveRegion="polite">
            {online ? orb.label : 'Connect to your PC first'}
          </Text>
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Emergency stop"
          onPress={() => {
            void talk.end();
            void emergencyStop().catch((e) => setError(describeError(e)));
          }}
          style={({ pressed }) => [
            st.side,
            st.stop,
            { transform: [{ scale: pressed ? 0.94 : 1 }] },
          ]}
        >
          <Water color={colors.red} deep={STOP_DEEP} fill={0.84} period={4600} light={0.4} />
          <GlassBall size={STOP_SIZE} shade={STOP_DEEP} />
          <View style={{ zIndex: 1 }}>
            <Text style={st.stopText}>STOP</Text>
          </View>
        </Pressable>
      </Glass>
    </KeyboardAvoidingView>
  );
}

const st = StyleSheet.create({
  screen: {
    borderRadius: radius.lg,
    overflow: 'hidden',
    backgroundColor: '#000',
    borderWidth: 1,
    borderColor: colors.border,
  },
  placeholder: { aspectRatio: 16 / 9, alignItems: 'center', justifyContent: 'center' },
  screenTag: {
    position: 'absolute',
    right: 10,
    bottom: 10,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    borderRadius: 16,
    paddingHorizontal: 12,
    minHeight: 32,
    overflow: 'hidden',
  },
  screenTagText: { color: colors.text, fontSize: 14, fontWeight: '600' },
  chat: {
    backgroundColor: colors.card,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: space.lg,
    gap: space.sm,
    minHeight: 90,
  },
  who: { color: colors.muted, fontWeight: '600', fontSize: 14 },
  you: { color: colors.text, fontSize: 16, lineHeight: 22 },
  jarvis: { color: colors.text, fontSize: 17, lineHeight: 24, fontWeight: '600' },
  statusRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  status: { color: colors.amber, fontSize: 15, lineHeight: 20, flex: 1 },
  muted: { color: colors.muted, fontSize: 15, lineHeight: 22 },
  dock: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    width: '92%',
    maxWidth: 460,
    alignSelf: 'center',
    marginTop: space.sm,
    marginBottom: space.lg,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    borderRadius: 36,
    overflow: 'hidden',
  },
  side: {
    width: 60,
    height: 60,
    borderRadius: 30,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.cardHi,
  },
  stop: {
    width: STOP_SIZE,
    height: STOP_SIZE,
    borderRadius: STOP_SIZE / 2,
    borderWidth: 0,
    backgroundColor: STOP_DEEP,
    overflow: 'hidden',
  },
  stopText: { color: '#fff', fontWeight: '800', fontSize: 14, letterSpacing: 0.5 },
  orb: {
    width: ORB_SIZE,
    height: ORB_SIZE,
    borderRadius: ORB_SIZE / 2,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: 'rgba(4, 34, 44, 0.35)', // clear glass: what is behind shows
    overflow: 'hidden',
  },
  orbLabel: { color: colors.text, fontSize: 14 },
});
