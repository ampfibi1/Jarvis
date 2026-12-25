import { useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import { describeError, runRoutine } from '../../services/session';
import { useAppState } from '../../state/store';
import { Icon } from '../../ui/Icon';
import { Tap } from '../../ui/Tap';
import { colors, font, radius, space, type } from '../../ui/theme';
import { t } from '../../i18n/language';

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
    <View style={{ gap: space.sm }}>
      <Text style={type.small}>{t('Routines')}</Text>
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        style={{ flexGrow: 0 }}
        contentContainerStyle={{ gap: space.sm }}
        keyboardShouldPersistTaps="handled"
      >
        {routines.map((r) => (
          <Tap
            key={r.routine_id}
            title={t('Run {name}', { name: r.name })}
            disabled={starting}
            onPress={() => void run(r.routine_id)}
            look={({ pressed, hovered }) => [
              st.chip,
              hovered || pressed ? { backgroundColor: colors.hover } : null,
              { opacity: starting ? 0.5 : 1 },
            ]}
          >
            <Icon name="play" size={14} color={colors.accent} />
            <Text style={st.name} numberOfLines={1}>
              {r.name}
            </Text>
          </Tap>
        ))}
      </ScrollView>
    </View>
  );
}

const st = StyleSheet.create({
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: 40,
    maxWidth: 260,
    paddingHorizontal: 14,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.cardHi,
  },
  name: { ...type.secondary, ...font.medium, color: colors.text, flexShrink: 1 },
});
