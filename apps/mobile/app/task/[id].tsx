import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Platform, ScrollView } from 'react-native';

import { ApprovalCard } from '../../src/features/approvals/ApprovalCard';
import { TaskTimeline } from '../../src/features/tasks/TaskTimeline';
import { refreshTasks } from '../../src/services/session';
import { store, useAppState } from '../../src/state/store';
import { Empty, styles } from '../../src/ui/components';
import { PageHeader } from '../../src/ui/Shell';
import { StatusHero } from '../../src/ui/StatusHero';
import { colors, space } from '../../src/ui/theme';
import { t, useLanguage } from '../../src/i18n/language';

export default function TaskScreen() {
  useLanguage();
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const task = useAppState((s) => (id ? s.tasks[id] : undefined));
  const approvalsMap = useAppState((s) => s.approvals);
  const approvals = useMemo(
    () => Object.values(approvalsMap).filter((a) => a.task_id === id),
    [approvalsMap, id],
  );

  // In a browser this may be the first page, opened before there is a connection.
  const online = useAppState((s) => s.connection === 'online');
  const [missing, setMissing] = useState<{ id: string; answered: boolean } | null>(null);
  useEffect(() => {
    if (!id || !online || store.getState().tasks[id]) return;
    void refreshTasks(100).then((answered) => setMissing({ id, answered }));
  }, [id, online]);

  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <PageHeader title={t('Task')} back={() => (router.canGoBack() ? router.back() : router.replace('/history'))} />
      <ScrollView
        contentContainerStyle={[styles.content, { gap: space.xl, paddingTop: space.xl }]}
        keyboardShouldPersistTaps="handled"
      >
        <StatusHero />
        {approvals.map((a) => (
          <ApprovalCard key={a.approval_id} approval={a} />
        ))}
        {task ? (
          <TaskTimeline task={task} />
        ) : missing?.id === id ? (
          <Empty icon="history" title={missing.answered ? t('Task not found') : t('Could not load this task')}>
            {missing.answered
              ? t('It is not among the latest tasks on the PC')
              : t('The PC did not answer. Open it again from History')}
          </Empty>
        ) : (
          <ActivityIndicator color={colors.muted} style={{ marginTop: 48 }} />
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
