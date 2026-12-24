import type { ReactNode } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';

import { colors, radius, space, type } from '../../ui/theme';

/** The top of every pairing page: whose app this is, and what to do here. */
export function PairIntro({ title, children }: { title: string; children: string }) {
  return (
    <View style={{ gap: space.lg }}>
      <Image
        source={require('../../../assets/icon.png')}
        style={{ width: 48, height: 48, borderRadius: 12 }}
        accessibilityIgnoresInvertColors
      />
      <View style={{ gap: space.xs }}>
        <Text accessibilityRole="header" style={[type.title, { fontSize: 24, lineHeight: 32 }]}>
          {title}
        </Text>
        <Text style={type.secondary}>{children}</Text>
      </View>
    </View>
  );
}

/** Why you are here again, for example because the PC removed this device. */
export function Notice({ children }: { children: string }) {
  return (
    <View style={st.notice}>
      <Text style={type.secondary}>{children}</Text>
    </View>
  );
}

/** A numbered step; its content opens when it is its turn. */
export function Step({
  n,
  title,
  state,
  children,
}: {
  n: number;
  title: string;
  state: 'done' | 'now' | 'later';
  children?: ReactNode;
}) {
  return (
    <View style={{ flexDirection: 'row', gap: space.md }}>
      <View style={[st.number, state === 'now' ? { backgroundColor: colors.primary, borderColor: colors.primary } : null]}>
        <Text style={[type.small, { color: state === 'now' ? colors.onPrimary : state === 'done' ? colors.green : colors.muted }]}>
          {n}
        </Text>
      </View>
      <View style={{ flex: 1, gap: space.sm, paddingTop: 2 }}>
        <Text style={[type.heading, state === 'now' ? null : { color: colors.muted }]}>
          {title}
          {state === 'done' ? ' (done)' : ''}
        </Text>
        {state === 'now' ? children : null}
      </View>
    </View>
  );
}

const st = StyleSheet.create({
  notice: { padding: space.md, borderRadius: radius.md, backgroundColor: colors.amberSoft },
  number: {
    width: 24,
    height: 24,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.borderHi,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
