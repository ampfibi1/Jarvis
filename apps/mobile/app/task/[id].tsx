import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect, useMemo } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Platform, ScrollView } from 'react-native';

import { ApprovalCard } from '../../src/features/approvals/ApprovalCard';
import { TaskTimeline } from '../../src/features/tasks/TaskTimeline';
import { refreshTasks } from '../../src/services/session';
import { store, useAppState } from '../../src/state/store';
import { styles } from '../../src/ui/components';
import { PageHeader } from '../../src/ui/Shell';
import { StatusHero } from '../../src/ui/StatusHero';
import { colors, space } from '../../src/ui/theme';

export default function TaskScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const task = useAppState((s) => (id ? s.tasks[id] : undefined));
  const approvalsMap = useAppState((s) => s.approvals);
  const approvals = useMemo(
    () => Object.values(approvalsMap).filter((a) => a.task_id === id),
    [approvalsMap, id],
  );

  useEffect(() => {
    if (!id) return;
    store.dispatch({ kind: 'set_current_task', taskId: id });
    if (!store.getState().tasks[id]) void refreshTasks(50);
  }, [id]);

  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <PageHeader title="Task" back={() => (router.canGoBack() ? router.back() : router.replace('/history'))} />
      <ScrollView
        contentContainerStyle={[styles.content, { gap: space.xl, paddingTop: space.xl }]}
        keyboardShouldPersistTaps="handled"
      >
        <StatusHero />
        {approvals.map((a) => (
          <ApprovalCard key={a.approval_id} approval={a} />
        ))}
        {task ? <TaskTimeline task={task} /> : <ActivityIndicator color={colors.muted} style={{ marginTop: 48 }} />}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
