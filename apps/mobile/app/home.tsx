import { useRouter } from 'expo-router';
import { useMemo, useRef, useState, type ComponentRef, type ReactNode } from 'react';
import {
  ActivityIndicator,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { cannotListen, needsAi } from '../src/features/ai/needsAi';
import { usePhoneService } from '../src/features/ai/phoneAi';
import { TurnOnAi } from '../src/features/ai/TurnOnAi';
import { useHandedAway } from '../src/features/handover';
import { InstallCard } from '../src/features/install/InstallCard';
import { ApprovalCard } from '../src/features/approvals/ApprovalCard';
import { RoutineRow } from '../src/features/routines/RoutineRow';
import { SaveRoutine } from '../src/features/routines/SaveRoutine';
import { PcPicture } from '../src/features/screen/PcPicture';
import { useLiveScreen } from '../src/features/screen/useLiveScreen';
import { canResume } from '../src/features/tasks/format';
import { TaskRow } from '../src/features/tasks/TaskRow';
import { decideSubmission } from '../src/features/tasks/submit';
import { UpdateCard } from '../src/features/updates/UpdateCard';
import { INTERRUPTIBLE, useConversation, type TalkPhase } from '../src/features/voice/useConversation';
import { MAX_ANSWER_LEN, MAX_INSTRUCTION_LEN, type Task } from '../src/protocol/types';
import { answerTask, describeError, emergencyStop, submitTask, taskCommand } from '../src/services/session';
import { isTerminal } from '../src/state/reducer';
import { useAppState } from '../src/state/store';
import { Button, ErrorText, Input, styles, type InputRef } from '../src/ui/components';
import { FadeIn } from '../src/ui/FadeIn';
import { Glass } from '../src/ui/Glass';
import { Icon, Mark } from '../src/ui/Icon';
import { KeyboardRoom } from '../src/ui/KeyboardRoom';
import { PageHeader } from '../src/ui/Shell';
import { StatusHero } from '../src/ui/StatusHero';
import { useOnStop } from '../src/ui/StopButton';
import { Tap } from '../src/ui/Tap';
import { colors, font, radius, space, type } from '../src/ui/theme';
import { useLayout } from '../src/ui/useLayout';
import { TalkButton, type TalkLook } from '../src/ui/TalkButton';
import { isRtl, later, said, t, useLanguage } from '../src/i18n/language';

/** The water in the talk button tells what JARVIS is doing. */
const TALK: Record<TalkPhase, { label: string } & TalkLook> = {
  off: { label: later('Tap to talk'), colour: 'blue', pace: 0.7, busy: 0 },
  listening: { label: later('Listening…'), colour: 'blue', pace: 0.9, busy: 0.2 },
  hearing: { label: later('Hearing you…'), colour: 'green', pace: 1.2, busy: 0.2 },
  thinking: { label: later('Understanding…'), colour: 'blue', pace: 2.6, busy: 1 },
  working: { label: later('Working on it…'), colour: 'blue', pace: 3.2, busy: 1 },
  approval: { label: later('Needs your OK'), colour: 'amber', pace: 1, busy: 0 },
  speaking: { label: later('Speaking…'), colour: 'green', pace: 1.6, busy: 0.4 },
};

const SIDE_SIZE = 56;

const TASK_ENDED: Partial<Record<string, string>> = {
  completed: later('Done'),
  failed: later('That did not work'),
  cancelled: later('Cancelled'),
};

/** Put into the text box, never sent by themselves. */
const EXAMPLES = [
  later("Open Chrome and search today's weather"),
  later('Write a shopping list in Notepad'),
  later('Tell me what is on my screen'),
];

/**
 * Home: the PC's screen live, a hands-free conversation with JARVIS, STOP.
 * The agent's individual steps are not shown here (Task details has them).
 */
export default function HomeScreen() {
  const language = useLanguage();
  const router = useRouter();
  const layout = useLayout();
  const desktop = layout === 'desktop';
  const online = useAppState((s) => s.connection === 'online');
  const stopped = useAppState((s) => s.status?.state === 'stopped');
  const current = useAppState((s) => (s.currentTaskId ? s.tasks[s.currentTaskId] : undefined));
  const deaf = useAppState((s) => cannotListen(s.status));
  const approvalsMap = useAppState((s) => s.approvals);

  const talk = useConversation();
  const ownAi = usePhoneService() !== null; // answers questions also without the PC
  useOnStop(() => void talk.end());
  const away = useHandedAway();
  const usable = online && away === null;
  useLiveScreen(usable);

  // Another phone was chosen on the PC: that one answers.
  const approvals = useMemo(() => (away === null ? Object.values(approvalsMap) : []), [approvalsMap, away]);

  const box = useRef<InputRef>(null);
  const [typing, setTyping] = useState(false);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Asked for something that needs AI. Stays set until the next request, so that
  // turning AI on changes the card into a short notice.
  const [aiCard, setAiCard] = useState(false);

  const running = current && !['completed', 'failed', 'cancelled'].includes(current.state);
  const asking = running && current.state === 'needs_user_input';
  const paused = running && canResume(current.state);
  const step = running ? [...current.steps].reverse().find((s) => s.state === 'running') : undefined;

  // In a conversation the answer comes through talk.reply, and the task before is
  // still the current one while the next request is understood.
  const result =
    current && !running && !talk.words && !(talk.active && talk.heard)
      ? said(current.message ?? TASK_ENDED[current.state] ?? '') || null
      : null;
  const you = talk.words ?? talk.heard ?? (current && (running || result) ? current.instruction : null);
  const reply = talk.words ? null : (talk.reply ?? result);
  const empty = !you && !reply && !running && approvals.length === 0 && !aiCard;

  // The newest words, and the buttons of an approval, are at the end.
  const scroller = useRef<ComponentRef<typeof ScrollView>>(null);
  const follow = () => {
    if (!empty && (desktop || talk.active || approvals.length > 0 || aiCard)) scroller.current?.scrollToEnd({ animated: true });
  };

  const write = () => {
    setTyping(true);
    box.current?.focus();
  };

  const onSendTyped = async () => {
    setError(null);
    const d = decideSubmission(text);
    if (d.kind === 'empty') return;
    if (d.kind === 'stop') {
      void talk.end();
      await emergencyStop().catch((e) => setError(describeError(e)));
      setText('');
      return;
    }
    if (d.kind === 'too_long') {
      setError(t('Too long ({n}/{max} characters).', { n: d.length, max: MAX_INSTRUCTION_LEN }));
      return;
    }
    if (asking && d.instruction.length > MAX_ANSWER_LEN) {
      setError(t('Too long ({n}/{max} characters).', { n: d.instruction.length, max: MAX_ANSWER_LEN }));
      return;
    }
    setBusy(true);
    setAiCard(false);
    try {
      // While JARVIS waits for an answer, what you type is that answer.
      if (asking) await answerTask(current.task_id, d.instruction);
      else await submitTask(d.instruction, 'text', language);
      setText('');
      setTyping(false);
    } catch (e) {
      if (deaf && needsAi(e)) setAiCard(true);
      else setError(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  const onTalk = () => {
    if (talk.active) return talk.tap();
    const none = deaf && !ownAi;
    setAiCard(none);
    if (!none) void talk.start();
  };

  const onTask = (command: 'task.resume' | 'task.cancel') => {
    if (!current) return;
    setError(null);
    void taskCommand(command, current.task_id).catch((e) => setError(describeError(e)));
  };

  // A typed task moves the water too.
  const now = running && talk.phase === 'off' ? (approvals.length ? TALK.approval : TALK.working) : TALK[talk.phase];

  const conversation = (
    <View style={{ gap: space.lg }}>
      {empty && away === null ? (
        <View style={{ gap: space.md }}>
          <View style={{ gap: space.xs }}>
            <Text style={type.title}>{t('What should JARVIS do?')}</Text>
            <Text style={type.secondary}>
              {t('Talk or type in your own language. The answer comes back in the same one.')}
            </Text>
          </View>
          <View style={styles.group}>
            {EXAMPLES.map((x) => t(x)).map((e, i) => (
              <Tap
                key={e}
                title={t('Example: {text}', { text: e })}
                onPress={() => {
                  setText(e);
                  write();
                }}
                look={({ hovered, pressed }) => [
                  st.example,
                  i ? styles.lineBorder : null,
                  hovered || pressed ? { backgroundColor: colors.cardHi } : null,
                ]}
              >
                <Text style={[type.secondary, { flex: 1 }]}>{e}</Text>
                <Icon name="chevron" size={16} color={colors.muted} />
              </Tap>
            ))}
          </View>
        </View>
      ) : null}

      {you ? (
        <FadeIn key={talk.active ? 'spoken' : you} style={st.you}>
          <Text style={type.body} numberOfLines={talk.words ? undefined : 8} accessibilityLabel={t('You: {text}', { text: you })}>
            {you}
          </Text>
        </FadeIn>
      ) : null}

      {running && approvals.length === 0 ? (
        <Said>
          <View style={[styles.row, { alignItems: 'flex-start' }]}>
            {asking || paused ? (
              <View style={{ paddingTop: 2 }}>
                <Icon name={asking ? 'question' : 'pause'} color={colors.amber} />
              </View>
            ) : (
              <ActivityIndicator size="small" color={colors.accent} />
            )}
            <Text
              style={[asking || paused ? type.body : type.secondary, { flex: 1 }]}
              numberOfLines={asking ? 8 : 3}
              accessibilityLiveRegion="polite"
            >
              {asking
                ? said(current.question ?? later('JARVIS needs an answer.'))
                : paused
                  ? said(current.message ?? later('Paused.'))
                  : said(step?.description ?? later('Working on it…'))}
            </Text>
          </View>
          {(paused || asking) && away === null ? (
            <View style={[styles.row, { flexWrap: 'wrap' }]}>
              {paused ? (
                <Button title={t('Resume')} onPress={() => onTask('task.resume')} />
              ) : (
                <Button title={t('Type an answer')} onPress={write} />
              )}
              <Button title={t('Cancel task')} variant="secondary" onPress={() => onTask('task.cancel')} />
            </View>
          ) : null}
        </Said>
      ) : null}

      {approvals.map((a) => (
        <FadeIn key={a.approval_id}>
          <ApprovalCard approval={a} />
        </FadeIn>
      ))}

      {reply ? (
        <FadeIn key={talk.active ? 'spoken' : reply}>
          <Said>
            <Text style={type.body} selectable numberOfLines={24} accessibilityLiveRegion="polite">
              {reply}
            </Text>
            {current && !running ? <SaveRoutine key={current.task_id} task={current} /> : null}
          </Said>
        </FadeIn>
      ) : current && !running ? (
        <SaveRoutine key={current.task_id} task={current} />
      ) : null}
      {aiCard ? (
        <FadeIn key={deaf ? 'off' : 'on'}>
          {deaf ? (
            <TurnOnAi onClose={() => setAiCard(false)} />
          ) : (
            <Said>
              <Text style={type.body} accessibilityLiveRegion="polite">
                {t('You can talk now')}
              </Text>
            </Said>
          )}
        </FadeIn>
      ) : null}
      <ErrorText>{error ?? talk.error}</ErrorText>
    </View>
  );

  const canSend = Boolean(text.trim()) && usable && !busy;
  const composer = (
    <View style={st.composer}>
      <Input
        ref={box}
        value={text}
        onChangeText={setText}
        placeholder={asking ? t('Type your answer') : t('Type what to do')}
        multiline
        autoFocus={!desktop}
        maxLength={MAX_INSTRUCTION_LEN}
        style={st.box}
        // On a keyboard Enter sends and Shift+Enter starts a new line.
        blurOnSubmit={Platform.OS === 'web'}
        onSubmitEditing={() => {
          if (Platform.OS === 'web' && canSend) void onSendTyped();
        }}
      />
      <Tap
        title={t('Send to PC')}
        disabled={!canSend}
        onPress={() => void onSendTyped()}
        look={({ hovered, pressed }) => [
          st.send,
          {
            backgroundColor: canSend ? (hovered ? colors.primaryHover : colors.primary) : colors.hover,
            transform: [{ scale: pressed ? 0.95 : 1 }],
          },
        ]}
      >
        {busy ? (
          <ActivityIndicator size="small" color={colors.muted} />
        ) : (
          <Icon name="send" color={canSend ? colors.onPrimary : colors.muted} />
        )}
      </Tap>
    </View>
  );

  const talkButton = (
    <View style={{ alignItems: 'center', gap: space.md }}>
      <TalkButton
        title={
          !talk.active
            ? t('Talk to JARVIS')
            : INTERRUPTIBLE.has(talk.phase)
              ? t('Interrupt and talk')
              : t('End conversation')
        }
        icon={talk.phase === 'speaking' ? 'sound' : 'mic'}
        look={now}
        level={talk.level}
        disabled={!usable && !ownAi && !talk.active}
        onPress={onTalk}
      />
      <Text style={type.small} accessibilityLiveRegion="polite">
        {talk.hint ?? (usable || ownAi || talk.active ? t(TALK[talk.phase].label) : away ? t('Handed over to {name}', { name: away }) : t('Connect to your PC first'))}
      </Text>
    </View>
  );

  const picture = away === null ? <LivePicture online={online} onPress={() => router.push('/screen')} /> : null;

  if (desktop) {
    return (
      <View style={styles.screen}>
        <PageHeader title={t('Assistant')} />
        <View style={{ flex: 1, flexDirection: 'row', minHeight: 0 }}>
          <ScrollView style={{ flex: 1 }} contentContainerStyle={st.stage}>
            <StatusHero />
            <UpdateCard />
            <InstallCard />
            {picture}
            <Recent />
          </ScrollView>
          <View style={st.panel}>
            <ScrollView
              ref={scroller}
              onContentSizeChange={follow}
              style={{ flex: 1 }}
              contentContainerStyle={{ padding: space.xl, flexGrow: 1 }}
              keyboardShouldPersistTaps="handled"
            >
              {conversation}
            </ScrollView>
            <View style={st.panelFoot}>
              {talkButton}
              {composer}
            </View>
          </View>
        </View>
      </View>
    );
  }

  return (
    <KeyboardRoom style={styles.screen}>
      <PageHeader title={t('Assistant')} stop={false} />
      <ScrollView
        ref={scroller}
        onContentSizeChange={follow}
        contentContainerStyle={[styles.content, { paddingBottom: space.sm }]}
        keyboardShouldPersistTaps="handled"
      >
        <StatusHero />
        <UpdateCard />
        <InstallCard />
        {picture}
        {conversation}
        {running || stopped || !usable ? null : <RoutineRow onError={setError} />}
      </ScrollView>
      {typing ? <View style={st.typing}>{composer}</View> : null}
      <Glass style={st.dock}>
        <Tap
          title={typing ? t('Hide the text box') : t('Type instead')}
          onPress={() => setTyping((t) => !t)}
          look={({ pressed, hovered }) => [
            st.side,
            { opacity: pressed ? 0.6 : 1 },
            typing || hovered ? { backgroundColor: colors.hover } : null,
          ]}
        >
          <Icon name="keyboard" size={22} color={colors.text} />
        </Tap>
        {talkButton}
        <Tap
          title={t('Emergency stop')}
          onPress={() => {
            void talk.end();
            void emergencyStop().catch((e) => setError(describeError(e)));
          }}
          look={({ pressed, hovered }) => [
            st.side,
            { backgroundColor: hovered || pressed ? colors.redHover : colors.red, transform: [{ scale: pressed ? 0.95 : 1 }] },
          ]}
        >
          <Text style={[st.stopText, isRtl() ? { letterSpacing: 0 } : null]}>{t('STOP')}</Text>
        </Tap>
      </Glass>
    </KeyboardRoom>
  );
}

/** The last finished tasks, under the picture where there is room for them. */
function Recent() {
  const router = useRouter();
  const tasks = useAppState((s) => s.tasks);
  const order = useAppState((s) => s.taskOrder);
  const last = order
    .map((id) => tasks[id])
    .filter((t) => t !== undefined && isTerminal(t))
    .slice(0, 4) as Task[];
  if (last.length === 0) return null;
  return (
    <View style={{ gap: space.sm, marginTop: space.sm }}>
      <View style={[styles.row, { justifyContent: 'space-between' }]}>
        <Text style={type.heading}>{t('Recent tasks')}</Text>
        <Button title={t('See all')} variant="ghost" small onPress={() => router.push('/history')} />
      </View>
      <View>
        {last.map((task, i) => (
          <TaskRow
            key={task.task_id}
            task={task}
            first={i === 0}
            last={i === last.length - 1}
            onPress={() => router.push(`/task/${task.task_id}`)}
          />
        ))}
      </View>
    </View>
  );
}

/** What JARVIS says: its mark beside plain words, no bubble. */
function Said({ children }: { children: ReactNode }) {
  return (
    <View style={{ flexDirection: 'row', gap: space.md }}>
      <View style={{ paddingTop: 2 }}>
        <Mark size={18} color={colors.muted} water={colors.muted} />
      </View>
      <View style={{ flex: 1, gap: space.md }}>{children}</View>
    </View>
  );
}

/** The PC as it is now; opens remote control. */
function LivePicture({ online, onPress }: { online: boolean; onPress: () => void }) {
  const shot = useAppState((s) => s.screenshot);
  return (
    <Tap
      title={t('Open remote control')}
      onPress={onPress}
      look={({ hovered }) => [st.picture, hovered ? { borderColor: colors.borderHi } : null]}
    >
      {({ hovered }) => (
        <>
          {shot ? (
            <PcPicture
              shot={shot}
              style={{ width: '100%', aspectRatio: shot.width / shot.height, opacity: online ? 1 : 0.4 }}
            />
          ) : (
            <View style={st.placeholder}>
              <Icon name="monitor" size={24} color={colors.muted} />
              <Text style={type.small}>{online ? t('Loading your PC screen…') : t('Your PC screen appears here')}</Text>
            </View>
          )}
          <Glass style={[st.tag, hovered ? { borderColor: colors.borderHi } : null]}>
            <Icon name="pointer" size={14} color={colors.text} />
            <Text style={[type.small, font.medium, { color: colors.text }]}>{t('Take control')}</Text>
          </Glass>
        </>
      )}
    </Tap>
  );
}

const st = StyleSheet.create({
  stage: { padding: space.xl, gap: space.lg, width: '100%', maxWidth: 1200, alignSelf: 'center' },
  panel: { width: 400, borderStartWidth: 1, borderStartColor: colors.border, backgroundColor: colors.deep },
  panelFoot: {
    gap: space.lg,
    padding: space.lg,
    paddingTop: space.xl,
    borderTopWidth: 1,
    borderTopColor: colors.border,
  },
  picture: {
    borderRadius: radius.lg,
    overflow: 'hidden',
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
  },
  placeholder: { aspectRatio: 16 / 9, alignItems: 'center', justifyContent: 'center', gap: space.sm },
  tag: {
    position: 'absolute',
    end: 12,
    bottom: 12,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    borderRadius: radius.md,
    paddingHorizontal: 10,
    minHeight: 32,
    overflow: 'hidden',
  },
  example: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44, paddingHorizontal: space.lg },
  you: {
    alignSelf: 'flex-end',
    maxWidth: '85%',
    backgroundColor: colors.cardHi,
    borderRadius: radius.lg,
    borderBottomEndRadius: 4,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  typing: { width: '100%', maxWidth: 760, alignSelf: 'center', paddingHorizontal: space.lg, paddingTop: space.sm },
  composer: { position: 'relative' },
  box: {
    minHeight: 52,
    maxHeight: 160,
    paddingVertical: 14,
    paddingStart: 14,
    paddingEnd: 56,
    borderRadius: radius.lg,
  },
  send: {
    position: 'absolute',
    end: 8,
    bottom: 8,
    width: 36,
    height: 36,
    borderRadius: radius.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  dock: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    width: '92%',
    maxWidth: 400,
    alignSelf: 'center',
    marginTop: space.sm,
    marginBottom: space.lg,
    paddingHorizontal: space.xl,
    paddingVertical: space.md,
    borderRadius: 28,
  },
  side: {
    width: SIDE_SIZE,
    height: SIDE_SIZE,
    borderRadius: SIDE_SIZE / 2,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.cardHi,
  },
  stopText: { ...font.medium, color: '#fff', fontSize: 13, letterSpacing: 0.4 },
});
