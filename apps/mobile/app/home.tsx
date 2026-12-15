import { Link, useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from 'react-native';

import { ApprovalCard } from '../src/features/approvals/ApprovalCard';
import { TASK_STATE_LABEL } from '../src/features/tasks/format';
import { decideSubmission } from '../src/features/tasks/submit';
import { MicButton } from '../src/features/voice/MicButton';
import { isStopCommand } from '../src/features/voice/stopWords';
import { useVoiceRecorder } from '../src/features/voice/useVoiceRecorder';
import { MAX_INSTRUCTION_LEN, type Language } from '../src/protocol/types';
import { describeError, emergencyStop, send, submitTask } from '../src/services/session';
import { useAppState } from '../src/state/store';
import { Button, Card, ErrorText, Input, Label, Muted, Tile, styles } from '../src/ui/components';
import { StatusHero } from '../src/ui/StatusHero';
import { StopButton } from '../src/ui/StopButton';
import { colors } from '../src/ui/theme';

const LANG_LABEL: Record<Language, string> = {
  en: 'English',
  bn: 'বাংলা',
  banglish: 'Banglish',
  mixed: 'Mixed',
};

export default function HomeScreen() {
  const router = useRouter();
  const online = useAppState((s) => s.connection === 'online');
  const stopped = useAppState((s) => s.status?.state === 'stopped');
  const currentTask = useAppState((s) => (s.currentTaskId ? s.tasks[s.currentTaskId] : undefined));
  const approvalsMap = useAppState((s) => s.approvals);
  const approvals = useMemo(() => Object.values(approvalsMap), [approvalsMap]);

  const [text, setText] = useState('');
  const [source, setSource] = useState<'text' | 'voice'>('text');
  const [language, setLanguage] = useState<Language | null>(null);
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const voice = useVoiceRecorder((r) => {
    setText(r.text);
    setLanguage(r.language);
    setSource('voice');
    // A spoken "stop"/"থামো" acts immediately: no edit step for an emergency.
    if (isStopCommand(r.text)) void doStop('Heard a stop command: sent STOP.');
  });

  const doStop = async (msg: string) => {
    try {
      await emergencyStop();
      setInfo(msg);
      setText('');
      setLanguage(null);
      setSource('text');
    } catch (e) {
      setError(describeError(e));
    }
  };

  const onSend = async () => {
    setError(null);
    setInfo(null);
    const d = decideSubmission(text);
    if (d.kind === 'empty') return;
    if (d.kind === 'stop') {
      await doStop('Stop word detected: sent STOP instead of a task.');
      return;
    }
    if (d.kind === 'too_long') {
      setError(`Too long (${d.length}/${MAX_INSTRUCTION_LEN} characters).`);
      return;
    }
    setBusy(true);
    try {
      const ev = await submitTask(d.instruction, source, source === 'voice' ? language : null);
      setText('');
      setLanguage(null);
      setSource('text');
      if (ev.type === 'task_created') router.push(`/task/${ev.payload.task.task_id}`);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <StatusHero />

        {stopped ? (
          <Button
            title="Resume"
            variant="success"
            disabled={!online}
            onPress={() => void send('resume', {}).catch((e) => setError(describeError(e)))}
          />
        ) : null}

        {approvals.map((a) => (
          <ApprovalCard key={a.approval_id} approval={a} />
        ))}

        <View style={{ paddingVertical: 8 }}>
          <MicButton
            phase={voice.phase}
            startedAt={voice.startedAt}
            onPressIn={() => void voice.start()}
            onPressOut={() => void voice.finish()}
            disabled={!online}
          />
        </View>

        <Card>
          <View style={[styles.row, { justifyContent: 'space-between' }]}>
            <Label>{source === 'voice' ? 'Check, then send' : 'Or type it'}</Label>
            {source === 'voice' && language ? (
              <Text style={{ color: colors.accent, fontSize: 13 }}>Voice · {LANG_LABEL[language]}</Text>
            ) : null}
          </View>
          <Input
            value={text}
            onChangeText={(t) => {
              setText(t);
              if (!t) {
                setSource('text');
                setLanguage(null);
              }
            }}
            placeholder="e.g. Open Chrome and search for today's weather"
            multiline
            maxLength={MAX_INSTRUCTION_LEN}
          />
          <Button title="Send to PC" busy={busy} disabled={!text.trim() || !online} onPress={() => void onSend()} />
          <ErrorText>{error ?? voice.error}</ErrorText>
          {info ? <Muted>{info}</Muted> : null}
        </Card>

        {currentTask ? (
          <Link href={`/task/${currentTask.task_id}`} asChild>
            <Pressable>
              <Card>
                <Muted>Current task · tap for details</Muted>
                <Text style={styles.text} numberOfLines={2}>
                  {currentTask.instruction}
                </Text>
                <Label>{TASK_STATE_LABEL[currentTask.state] ?? currentTask.state}</Label>
              </Card>
            </Pressable>
          </Link>
        ) : null}

        <StopButton />

        <View style={styles.row}>
          <Tile icon="🖥️" title="PC screen" onPress={() => router.push('/screen')} />
          <Tile icon="🕘" title="History" onPress={() => router.push('/history')} />
          <Tile icon="⚙️" title="Settings" onPress={() => router.push('/settings')} />
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
