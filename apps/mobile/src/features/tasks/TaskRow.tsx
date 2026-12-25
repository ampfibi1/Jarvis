import { StyleSheet, Text, View } from 'react-native';

import type { Task } from '../../protocol/types';
import { atEnd, atStart } from '../../i18n/language';
import { Dot, TONE } from '../../ui/components';
import { Icon } from '../../ui/Icon';
import { Tap } from '../../ui/Tap';
import { colors, radius, space, type } from '../../ui/theme';
import { useLayout } from '../../ui/useLayout';
import { TASK_TONE, formatClock, stateLabel } from './format';

/** One task in a list: how it went, what was asked, when. */
export function TaskRow({
  task,
  first,
  last,
  onPress,
}: {
  task: Task;
  first: boolean;
  last: boolean;
  onPress: () => void;
}) {
  const phone = useLayout() === 'phone';
  const tone = TASK_TONE[task.state] ?? 'neutral';
  const state = stateLabel(task.state);
  return (
    <Tap
      title={`${task.instruction}, ${state}`}
      onPress={onPress}
      look={({ hovered, pressed }) => [
        st.item,
        first ? st.first : null,
        last ? st.last : null,
        hovered || pressed ? { backgroundColor: colors.cardHi } : null,
      ]}
    >
      <View style={phone ? { alignSelf: 'flex-start', paddingTop: 7 } : null}>
        <Dot tone={tone} />
      </View>
      <View style={[{ flex: 1 }, phone ? { gap: 2 } : { flexDirection: 'row', alignItems: 'center', gap: space.lg }]}>
        <Text style={[type.body, phone ? null : { flex: 1, fontSize: 14 }, atStart()]} numberOfLines={phone ? 2 : 1}>
          {task.instruction}
        </Text>
        <Text style={[type.small, tone === 'ok' ? null : { color: TONE[tone].ink }]}>{state}</Text>
      </View>
      <Text style={[type.small, st.time, atEnd()]}>{formatClock(task.created_at)}</Text>
      <Icon name="chevron" size={16} color={colors.muted} />
    </Tap>
  );
}

const st = StyleSheet.create({
  item: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    minHeight: 48,
    paddingVertical: 10,
    paddingHorizontal: space.lg,
    backgroundColor: colors.card,
    borderColor: colors.border,
    borderStartWidth: 1,
    borderEndWidth: 1,
    borderBottomWidth: 1,
  },
  first: { borderTopWidth: 1, borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg },
  last: { borderBottomLeftRadius: radius.lg, borderBottomRightRadius: radius.lg },
  time: { fontVariant: ['tabular-nums'], minWidth: 40 },
});
