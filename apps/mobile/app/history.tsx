import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import { ActivityIndicator, RefreshControl, SectionList, Text, View } from 'react-native';

import { groupByDay } from '../src/features/tasks/format';
import { TaskRow } from '../src/features/tasks/TaskRow';
import type { Task } from '../src/protocol/types';
import { refreshTasks } from '../src/services/session';
import { useAppState } from '../src/state/store';
import { Empty, IconButton, styles } from '../src/ui/components';
import { PageHeader } from '../src/ui/Shell';
import { colors, space, type } from '../src/ui/theme';
import { t, useLanguage } from '../src/i18n/language';

export default function HistoryScreen() {
  const language = useLanguage();
  const router = useRouter();
  const tasksMap = useAppState((s) => s.tasks);
  const order = useAppState((s) => s.taskOrder);
  const today = new Date().toDateString(); // the page may stay open over midnight
  const days = useMemo(
    () => groupByDay(order.map((id) => tasksMap[id]).filter((t): t is Task => t !== undefined)),
    [tasksMap, order, today, language],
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
    <View style={styles.screen}>
      <PageHeader title={t('History')}>
        {refreshing ? (
          <View style={[styles.center, { width: 36, height: 36 }]}>
            <ActivityIndicator size="small" color={colors.muted} />
          </View>
        ) : (
          <IconButton icon="refresh" title={t('Refresh')} size={36} onPress={() => void load()} />
        )}
      </PageHeader>
      <SectionList
        style={{ flex: 1 }}
        contentContainerStyle={[styles.content, { gap: 0, paddingTop: space.xl }]}
        sections={days}
        keyExtractor={(t) => t.task_id}
        stickySectionHeadersEnabled={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void load()} tintColor={colors.text} />}
        ListEmptyComponent={
          refreshing ? undefined : (
            <Empty icon="history" title={t('No tasks yet')}>
              {t('Everything you ask JARVIS is listed here, with each step it took')}
            </Empty>
          )
        }
        renderSectionHeader={({ section }) => (
          <Text style={[type.small, { marginBottom: space.sm }]}>{section.title}</Text>
        )}
        renderSectionFooter={() => <View style={{ height: space.xl }} />}
        renderItem={({ item, index, section }) => (
          <TaskRow
            task={item}
            first={index === 0}
            last={index === section.data.length - 1}
            onPress={() => router.push(`/task/${item.task_id}`)}
          />
        )}
      />
    </View>
  );
}
