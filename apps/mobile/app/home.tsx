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
import { Button, ErrorText, Input, Tile, styles } from '../src/ui/components';
import { StatusHero } from '../src/ui/StatusHero';
import { colors, radius, space } from '../src/ui/theme';

const ORB: Record<TalkPhase, { label: string; color: string }> = {
  off: { label: 'Tap to talk', color: colors.accent },
  listening: { label: 'Listening…', color: colors.green },
  hearing: { label: 'Hearing you…', color: colors.green },
  thinking: { label: 'Understanding…', color: colors.amber },
  working: { label: 'Working on it…', color: colors.amber },
  approval: { label: 'Needs your OK', color: colors.amber },
  speaking: { label: 'Speaking…', color: colors.accent },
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
          <View style={st.screenTag}>
            <Text style={st.screenTagText}>🖐 Tap to control</Text>
          </View>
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
            <Text style={st.status} numberOfLines={asking ? 6 : 2}>
              {asking
                ? `❓ ${current.question ?? 'JARVIS needs an answer.'}`
                : paused
                  ? `⏸ ${current.message ?? 'Paused.'}`
                  : `⏳ ${step?.description ?? 'Working on it…'}`}
            </Text>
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
          {!talk.heard && !talk.reply && !running ? (
            <Text style={st.muted}>
              Tap the button and just talk, in English, বাংলা or Banglish. For example: "open Chrome
              and search today's weather". JARVIS does it on your PC and tells you when it's done.
            </Text>
          ) : null}
          <ErrorText>{error ?? talk.error}</ErrorText>
        </View>

        {typing ? (
          <View style={{ gap: space.sm }}>
            <Input
              value={text}
              onChangeText={setText}
              placeholder={asking ? 'Type your answer…' : 'Type an instruction…'}
              multiline
              autoFocus
              maxLength={MAX_INSTRUCTION_LEN}
            />
            <Button title="Send to PC" busy={busy} disabled={!text.trim() || !online} onPress={() => void onSendTyped()} />
          </View>
        ) : null}

        <View style={styles.row}>
          <Tile icon="🖥️" title="Remote control" onPress={() => router.push('/screen')} />
          <Tile icon="🕘" title="History" onPress={() => router.push('/history')} />
          <Tile icon="⚙️" title="Settings" onPress={() => router.push('/settings')} />
        </View>
      </ScrollView>

      <View style={st.bar}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Type instead"
          onPress={() => setTyping((t) => !t)}
          style={st.side}
        >
          <Text style={st.sideIcon}>⌨️</Text>
        </Pressable>
        <View style={{ alignItems: 'center', gap: 6 }}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={talk.active ? 'End conversation' : 'Talk to JARVIS'}
            disabled={!online}
            onPress={() => void (talk.active ? talk.end() : talk.start())}
            style={({ pressed }) => [
              st.orb,
              { backgroundColor: orb.color, opacity: !online ? 0.4 : pressed ? 0.8 : 1 },
            ]}
          >
            <Text style={st.orbIcon}>{talk.active ? (talk.phase === 'speaking' ? '🔊' : '🎙️') : '🎙️'}</Text>
          </Pressable>
          <Text style={st.orbLabel}>{online ? orb.label : 'Connect to your PC first'}</Text>
        </View>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Emergency stop"
          onPress={() => {
            void talk.end();
            void emergencyStop().catch((e) => setError(describeError(e)));
          }}
          style={[st.side, { backgroundColor: colors.red, borderColor: colors.red }]}
        >
          <Text style={st.stopText}>STOP</Text>
        </Pressable>
      </View>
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
    right: 8,
    bottom: 8,
    backgroundColor: 'rgba(11,18,32,0.8)',
    borderRadius: 10,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  screenTagText: { color: colors.text, fontSize: 12, fontWeight: '600' },
  chat: {
    backgroundColor: colors.card,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: space.lg,
    gap: space.sm,
    minHeight: 90,
  },
  who: { color: colors.muted, fontWeight: '700', fontSize: 12 },
  you: { color: colors.text, fontSize: 15 },
  jarvis: { color: colors.text, fontSize: 16, fontWeight: '600' },
  status: { color: colors.amber, fontSize: 14 },
  muted: { color: colors.muted, fontSize: 14 },
  bar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: space.xl,
    paddingTop: space.md,
    paddingBottom: space.lg,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    backgroundColor: colors.card,
  },
  side: {
    width: 64,
    height: 64,
    borderRadius: 32,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.cardHi,
  },
  sideIcon: { fontSize: 24 },
  stopText: { color: '#fff', fontWeight: '800', fontSize: 14, letterSpacing: 1 },
  orb: {
    width: 96,
    height: 96,
    borderRadius: 48,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 5,
    borderColor: colors.accentSoft,
  },
  orbIcon: { fontSize: 38 },
  orbLabel: { color: colors.muted, fontSize: 13 },
});
