import { useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView } from 'react-native';

import { ApprovalCard } from '../../src/features/approvals/ApprovalCard';
import { TaskTimeline } from '../../src/features/tasks/TaskTimeline';
import { refreshTasks } from '../../src/services/session';
import { store, useAppState } from '../../src/state/store';
import { Muted, styles } from '../../src/ui/components';
import { ConnectionBadge } from '../../src/ui/ConnectionBadge';

export default function TaskScreen() {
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
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <ConnectionBadge />
        {approvals.map((a) => (
          <ApprovalCard key={a.approval_id} approval={a} />
        ))}
        {task ? <TaskTimeline task={task} /> : <Muted>Loading task…</Muted>}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
