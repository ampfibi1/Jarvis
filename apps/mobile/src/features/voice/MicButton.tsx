import { Pressable, StyleSheet, Text, View } from 'react-native';

import { colors } from '../../ui/theme';
import { useNow } from '../../util/useNow';
import type { VoicePhase } from './useVoiceRecorder';

/** Hold to talk, release to transcribe. */
export function MicButton({
  phase,
  startedAt,
  onPressIn,
  onPressOut,
  disabled,
}: {
  phase: VoicePhase;
  startedAt: number | null;
  onPressIn: () => void;
  onPressOut: () => void;
  disabled?: boolean;
}) {
  const now = useNow(250);
  const secs = startedAt ? Math.floor((now - startedAt) / 1000) : 0;
  const label =
    phase === 'recording'
      ? `Recording… ${secs}s (release to send)`
      : phase === 'transcribing'
        ? 'Transcribing on PC…'
        : 'Hold to talk';
  return (
    <View style={{ alignItems: 'center', gap: 6 }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Hold to talk"
        disabled={disabled || phase === 'transcribing'}
        onPressIn={onPressIn}
        onPressOut={onPressOut}
        style={[
          s.mic,
          {
            backgroundColor: phase === 'recording' ? colors.red : colors.accent,
            opacity: disabled || phase === 'transcribing' ? 0.5 : 1,
          },
        ]}
      >
        <Text style={s.icon}>{phase === 'recording' ? '●' : 'MIC'}</Text>
      </Pressable>
      <Text style={s.label}>{label}</Text>
    </View>
  );
}

const s = StyleSheet.create({
  mic: { width: 84, height: 84, borderRadius: 42, alignItems: 'center', justifyContent: 'center' },
  icon: { fontSize: 20, fontWeight: '800', color: '#fff' },
  label: { color: colors.muted, fontSize: 13 },
});
