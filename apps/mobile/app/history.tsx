import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import { FlatList, Pressable, RefreshControl, Text, View } from 'react-native';

import { TASK_STATE_LABEL, formatTime } from '../src/features/tasks/format';
import { refreshTasks } from '../src/services/session';
import type { Task } from '../src/protocol/types';
import { useAppState } from '../src/state/store';
import { Card, Muted, styles } from '../src/ui/components';
import { colors } from '../src/ui/theme';

export default function HistoryScreen() {
  const router = useRouter();
  const tasksMap = useAppState((s) => s.tasks);
  const order = useAppState((s) => s.taskOrder);
  const tasks = useMemo(
    () => order.map((id) => tasksMap[id]).filter((t): t is Task => t !== undefined),
    [tasksMap, order],
  );
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setRefreshing(true);
    await refreshTasks(20);
    setRefreshing(false);
  }, []);

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  return (
    <FlatList
      style={styles.screen}
      contentContainerStyle={styles.content}
      data={tasks}
      keyExtractor={(t) => t.task_id}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void load()} tintColor={colors.text} />}
      ListEmptyComponent={<Muted>No tasks yet.</Muted>}
      renderItem={({ item }) => (
        <Pressable onPress={() => router.push(`/task/${item.task_id}`)}>
          <Card>
            <Text style={styles.text} numberOfLines={2}>
              {item.instruction}
            </Text>
            <View style={[styles.row, { justifyContent: 'space-between' }]}>
              <Text style={{ color: stateColor(item.state), fontWeight: '600' }}>
                {TASK_STATE_LABEL[item.state] ?? item.state}
              </Text>
              <Muted>{formatTime(item.created_at)}</Muted>
            </View>
          </Card>
        </Pressable>
      )}
    />
  );
}

function stateColor(s: string) {
  if (s === 'completed') return colors.green;
  if (s === 'failed' || s === 'cancelled') return colors.redText;
  return colors.amber;
}
