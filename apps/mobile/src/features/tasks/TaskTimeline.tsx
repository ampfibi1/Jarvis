import { useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';

import { MAX_ANSWER_LEN, type Task } from '../../protocol/types';
import { answerTask, describeError, taskCommand } from '../../services/session';
import { Badge, Button, Card, ErrorText, Input, styles } from '../../ui/components';
import { Icon } from '../../ui/Icon';
import { colors, space, type } from '../../ui/theme';
import { SaveRoutine } from '../routines/SaveRoutine';
import { STEP_ICON, TASK_TONE, canCancel, canPause, canResume, formatTime, stateLabel } from './format';
import { atStart, later, said, t } from '../../i18n/language';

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

  const from = [
    task.source === 'voice' ? t('Spoken') : t('Typed'),
    task.origin_device ? t('on {name}', { name: said(task.origin_device) }) : null,
    formatTime(task.created_at),
  ].filter(Boolean);

  return (
    <View style={{ gap: space.xl }}>
      <View style={{ gap: space.md }}>
        <Badge tone={TASK_TONE[task.state] ?? 'neutral'}>{stateLabel(task.state)}</Badge>
        <View style={{ gap: space.xs }}>
          <Text style={[type.title, atStart()]} selectable>
            {task.instruction}
          </Text>
          <Text style={type.small}>{from.join(', ')}</Text>
        </View>
        {task.message ? (
          <Text style={[type.body, { color: colors.secondary }, atStart()]} selectable>
            {said(task.message)}
          </Text>
        ) : null}
        {canCancel(task.state) ? (
          <View style={styles.row}>
            {canResume(task.state) ? (
              <Button
                title={t('Resume')}
                icon="play"
                busy={busy === 'resume'}
                onPress={() => void run('resume', () => taskCommand('task.resume', task.task_id))}
              />
            ) : (
              <Button
                title={t('Pause')}
                icon="pause"
                variant="secondary"
                disabled={!canPause(task.state)}
                busy={busy === 'pause'}
                onPress={() => void run('pause', () => taskCommand('task.pause', task.task_id))}
              />
            )}
            <Button
              title={t('Cancel task')}
              variant="secondary"
              busy={busy === 'cancel'}
              onPress={() => void run('cancel', () => taskCommand('task.cancel', task.task_id))}
            />
          </View>
        ) : null}
        <SaveRoutine key={task.task_id} task={task} />
        <ErrorText>{error}</ErrorText>
      </View>

      {task.state === 'needs_user_input' ? (
        <Card style={{ gap: space.md }}>
          <Text style={type.heading}>{said(task.question ?? later('Please answer to continue.'))}</Text>
          <Input
            value={answer}
            onChangeText={setAnswer}
            placeholder={t('Your answer')}
            maxLength={MAX_ANSWER_LEN}
            multiline
          />
          <Button
            title={t('Send answer')}
            busy={busy === 'answer'}
            disabled={!answer.trim()}
            onPress={async () => {
              if (await run('answer', () => answerTask(task.task_id, answer.trim()))) setAnswer('');
            }}
          />
        </Card>
      ) : null}

      <View style={{ gap: space.md }}>
        <Text style={type.heading}>{t('Steps')}</Text>
        {task.steps.length === 0 ? <Text style={type.secondary}>{t('No steps yet')}</Text> : null}
        <View>
          {task.steps.map((s, i) => (
            <View key={s.step_id} style={{ flexDirection: 'row', gap: space.md }}>
              <View style={{ alignItems: 'center' }}>
                <View style={st.node}>
                  {s.state === 'running' ? (
                    <ActivityIndicator size="small" color={colors.accent} />
                  ) : (
                    <Icon name={STEP_ICON[s.state] ?? 'clock'} size={14} color={STEP_COLOR[s.state] ?? colors.muted} />
                  )}
                </View>
                {i < task.steps.length - 1 ? <View style={st.line} /> : null}
              </View>
              <View style={{ flex: 1, paddingTop: 3, paddingBottom: space.lg, gap: 2 }}>
                <Text style={[type.body, atStart()]}>{said(s.description)}</Text>
                <Text style={[type.mono, { color: colors.muted }, atStart()]}>
                  {s.tool}
                  {s.error_code ? <Text style={{ color: colors.redText }}>  {s.error_code}</Text> : null}
                </Text>
              </View>
            </View>
          ))}
        </View>
      </View>
    </View>
  );
}

const st = StyleSheet.create({
  node: {
    width: 28,
    height: 28,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.card,
    alignItems: 'center',
    justifyContent: 'center',
  },
  line: { flex: 1, width: 1, backgroundColor: colors.borderHi, marginVertical: 4 },
});
