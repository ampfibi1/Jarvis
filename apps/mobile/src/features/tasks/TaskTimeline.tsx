import { useState } from 'react';
import { Text, View } from 'react-native';

import { MAX_ANSWER_LEN, type Task } from '../../protocol/types';
import { answerTask, describeError, taskCommand } from '../../services/session';
import { Button, Card, ErrorText, Input, Label, Muted, styles } from '../../ui/components';
import { Icon } from '../../ui/Icon';
import { colors } from '../../ui/theme';
import { SaveRoutine } from '../routines/SaveRoutine';
import { STEP_ICON, TASK_STATE_LABEL, canCancel, canPause, canResume } from './format';

const STEP_COLOR: Record<string, string> = {
  succeeded: colors.green,
  failed: colors.redText,
  rejected: colors.redText,
  running: colors.accent,
  awaiting_approval: colors.amber,
};

export function TaskTimeline({ task }: { task: Task }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState('');

  const run = async (key: string, fn: () => Promise<unknown>) => {
    setBusy(key);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      setError(describeError(e));
      return false;
    } finally {
      setBusy(null);
    }
  };

  return (
    <View style={{ gap: 12 }}>
      <Card>
        <Muted>Instruction ({task.source})</Muted>
        <Text style={styles.text}>{task.instruction}</Text>
        <View style={[styles.row, { justifyContent: 'space-between' }]}>
          <Label>{TASK_STATE_LABEL[task.state] ?? task.state}</Label>
          {task.origin_device ? <Muted>from {task.origin_device}</Muted> : null}
        </View>
        {task.message ? <Text style={styles.text}>{task.message}</Text> : null}
      </Card>

      {task.state === 'needs_user_input' ? (
        <Card style={{ borderColor: colors.accent, borderWidth: 2 }}>
          <Label>JARVIS asks</Label>
          <Text style={styles.text}>{task.question ?? 'Please answer to continue.'}</Text>
          <Input
            value={answer}
            onChangeText={setAnswer}
            placeholder="Your answer"
            maxLength={MAX_ANSWER_LEN}
            multiline
          />
          <Button
            title="Send answer"
            busy={busy === 'answer'}
            disabled={!answer.trim()}
            onPress={async () => {
              if (await run('answer', () => answerTask(task.task_id, answer.trim()))) setAnswer('');
            }}
          />
        </Card>
      ) : null}

      <View style={styles.row}>
        {canResume(task.state) ? (
          <Button
            title="Resume"
            style={{ flex: 1 }}
            busy={busy === 'resume'}
            onPress={() => void run('resume', () => taskCommand('task.resume', task.task_id))}
          />
        ) : (
          <Button
            title="Pause"
            variant="secondary"
            style={{ flex: 1 }}
            disabled={!canPause(task.state)}
            busy={busy === 'pause'}
            onPress={() => void run('pause', () => taskCommand('task.pause', task.task_id))}
          />
        )}
        <Button
          title="Cancel"
          variant="secondary"
          style={{ flex: 1 }}
          disabled={!canCancel(task.state)}
          busy={busy === 'cancel'}
          onPress={() => void run('cancel', () => taskCommand('task.cancel', task.task_id))}
        />
      </View>
      <ErrorText>{error}</ErrorText>
      <SaveRoutine key={task.task_id} task={task} />

      <Card>
        <Label>Steps</Label>
        {task.steps.length === 0 ? <Muted>No steps yet.</Muted> : null}
        {task.steps.map((s, i) => (
          <View key={s.step_id} style={[styles.row, { alignItems: 'flex-start' }]}>
            <View style={{ width: 24, paddingTop: 2 }}>
              <Icon name={STEP_ICON[s.state] ?? 'clock'} size={18} color={STEP_COLOR[s.state] ?? colors.muted} />
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.text}>
                {i + 1}. {s.description}
              </Text>
              <Muted>
                {s.tool}
                {s.error_code ? `  ·  ${s.error_code}` : ''}
              </Muted>
            </View>
          </View>
        ))}
      </Card>
    </View>
  );
}
