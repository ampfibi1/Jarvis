import { useState, type ReactNode } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import { MAX_KEYBOARD_TYPE_LEN } from '../../protocol/types';
import { Button, Input, styles, useControlHeight } from '../../ui/components';
import { Tap } from '../../ui/Tap';
import { colors, font, radius, type } from '../../ui/theme';
import { fromLeft, t } from '../../i18n/language';
import { F_KEYS, MODS, MORE_KEYS, OLD_KEYS, OLD_SHORTCUTS, SHORTCUTS, type PcKeys } from './pcKeys';

/** What you write, always in sight: it goes to the PC with Enter or the button. */
export function TypeLine({ keys, autoFocus }: { keys: PcKeys; autoFocus?: boolean }) {
  return (
    <View style={styles.row}>
      <View style={{ flex: 1 }}>
        <Input
          value={keys.text}
          onChangeText={keys.change}
          placeholder={t('Text to type on the PC')}
          maxLength={MAX_KEYBOARD_TYPE_LEN}
          onSubmitEditing={keys.type}
          onKeyPress={(e) => keys.pressed(e.nativeEvent.key)}
          blurOnSubmit={false}
          autoFocus={autoFocus}
        />
      </View>
      <Button title={t('Type')} disabled={!keys.text} onPress={keys.type} />
    </View>
  );
}

/** Side by side to swipe through, or in as many rows as they need. */
function Keys({ oneRow, children }: { oneRow?: boolean; children: ReactNode }) {
  if (!oneRow) return <View style={[st.wrap, fromLeft()]}>{children}</View>;
  return (
    <ScrollView
      horizontal
      keyboardShouldPersistTaps="handled" // the phone's keyboard stays open
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={[st.row, fromLeft()]}
    >
      {children}
    </ScrollView>
  );
}

export function KeyPad({ keys, all, oneRow }: { keys: PcKeys; all: boolean; oneRow?: boolean }) {
  const [f, setF] = useState(false);
  return (
    <Keys oneRow={oneRow}>
      {all
        ? MODS.map((m) => (
            <Key
              key={m.key}
              label={m.label}
              held={keys.mods.includes(m.key)}
              onPress={() => keys.mod(m.key)}
            />
          ))
        : null}
      {OLD_KEYS.map((k) => (
        <Key key={k.key} label={t(k.label)} onPress={() => keys.key(k.key)} />
      ))}
      {all ? MORE_KEYS.map((k) => <Key key={k.key} label={k.label} onPress={() => keys.key(k.key)} />) : null}
      {all ? <Key label="F1–F12" held={f} onPress={() => setF((on) => !on)} /> : null}
      {all && f ? F_KEYS.map((k) => <Key key={k.key} label={k.label} onPress={() => keys.key(k.key)} />) : null}
    </Keys>
  );
}

export function Shortcuts({ keys, all, oneRow }: { keys: PcKeys; all: boolean; oneRow?: boolean }) {
  return (
    <Keys oneRow={oneRow}>
      {(all ? SHORTCUTS : OLD_SHORTCUTS).map((s) => (
        <Key key={s.label} label={t(s.label)} onPress={() => keys.shortcut(s.keys)} />
      ))}
    </Keys>
  );
}

/** One key, drawn as a keycap. `held`: it waits for the next key. */
function Key({ label, held, onPress }: { label: string; held?: boolean; onPress: () => void }) {
  const height = useControlHeight();
  return (
    <Tap
      title={label}
      selected={held}
      onPress={onPress}
      look={({ pressed, hovered }) => [
        st.key,
        { height, minWidth: height },
        hovered || pressed ? { backgroundColor: colors.hover } : null,
        held ? { backgroundColor: colors.accentSoft, borderColor: colors.accent } : null,
        pressed ? { borderBottomWidth: 1, marginTop: 1 } : null,
      ]}
    >
      <Text style={[type.small, font.medium, { color: held ? colors.accent : colors.text }]}>{label}</Text>
    </Tap>
  );
}

const st = StyleSheet.create({
  wrap: { flexWrap: 'wrap', gap: 6 },
  row: { gap: 6 },
  key: {
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 11,
    borderRadius: radius.sm,
    borderWidth: 1,
    borderBottomWidth: 2,
    borderColor: colors.border,
    backgroundColor: colors.cardHi,
  },
});
