import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text } from 'react-native';

import { describeError, runRoutine } from '../../services/session';
import { useAppState } from '../../state/store';
import { Icon } from '../../ui/Icon';
import { colors, space } from '../../ui/theme';

/** The saved routines, one tap each. */
export function RoutineRow({ onError }: { onError: (message: string | null) => void }) {
  const routines = useAppState((s) => s.routines);
  const [starting, setStarting] = useState(false);
  if (routines.length === 0) return null;

  const run = async (id: number) => {
    setStarting(true);
    onError(null);
    try {
      await runRoutine(id);
    } catch (e) {
      onError(describeError(e));
    } finally {
      setStarting(false);
    }
  };

  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      style={{ flexGrow: 0 }}
      contentContainerStyle={{ gap: space.sm }}
      keyboardShouldPersistTaps="handled"
    >
      {routines.map((r) => (
        <Pressable
          key={r.routine_id}
          accessibilityRole="button"
          accessibilityLabel={`Run ${r.name}`}
          disabled={starting}
          onPress={() => void run(r.routine_id)}
          style={({ pressed }) => [st.chip, { opacity: starting ? 0.5 : pressed ? 0.7 : 1 }]}
        >
          <Icon name="play" size={16} color={colors.accent} />
          <Text style={st.name} numberOfLines={1}>
            {r.name}
          </Text>
        </Pressable>
      ))}
    </ScrollView>
  );
}

const st = StyleSheet.create({
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: 44,
    maxWidth: 260,
    paddingHorizontal: space.lg,
    borderRadius: 22,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.cardHi,
  },
  name: { color: colors.text, fontSize: 15, fontWeight: '600', flexShrink: 1 },
});
