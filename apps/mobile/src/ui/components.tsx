import { useState, type ComponentRef, type ReactNode, type Ref } from 'react';
import {
  ActivityIndicator,
  Platform,
  StyleSheet,
  Text,
  TextInput,
  View,
  type StyleProp,
  type TextInputProps,
  type TextStyle,
  type ViewStyle,
} from 'react-native';

import { atEnd, atStart, direction } from '../i18n/language';
import { Glass } from './Glass';
import { Icon, type IconName } from './Icon';
import { Tap } from './Tap';
import { EASE, colors, font, radius, space, type } from './theme';
import { useLayout } from './useLayout';

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';

const LOOK: Record<Variant, { bg: string; hover: string; ink: string; edge: string }> = {
  primary: { bg: colors.primary, hover: colors.primaryHover, ink: colors.onPrimary, edge: 'transparent' },
  secondary: { bg: colors.cardHi, hover: colors.hover, ink: colors.text, edge: colors.border },
  ghost: { bg: 'transparent', hover: colors.cardHi, ink: colors.secondary, edge: 'transparent' },
  danger: { bg: colors.cardHi, hover: colors.redSoft, ink: colors.redText, edge: colors.border },
};

/** Tall enough for a finger; tighter where there is a mouse. */
export function useControlHeight(small = false): number {
  const desktop = useLayout() === 'desktop';
  if (small) return desktop ? 28 : 36;
  return desktop ? 36 : 44;
}

export function Button({
  title,
  onPress,
  variant = 'primary',
  icon,
  small,
  disabled,
  busy,
  style,
}: {
  title: string;
  onPress: () => void;
  variant?: Variant;
  icon?: IconName;
  small?: boolean;
  disabled?: boolean;
  busy?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  const { bg, hover, ink, edge } = LOOK[variant];
  const height = useControlHeight(small);
  return (
    <Tap
      title={title}
      onPress={onPress}
      disabled={disabled || busy}
      look={({ pressed, hovered }) => [
        styles.button,
        {
          minHeight: height,
          paddingHorizontal: small ? 10 : 14,
          backgroundColor: hovered || pressed ? hover : bg,
          borderColor: edge,
          opacity: disabled ? 0.4 : 1,
          transform: [{ scale: pressed ? 0.98 : 1 }],
        },
        style,
      ]}
    >
      {busy ? (
        <ActivityIndicator size="small" color={ink} />
      ) : (
        <>
          {icon ? <Icon name={icon} size={16} color={ink} /> : null}
          <Text style={[styles.buttonText, { color: ink }, small ? { fontSize: 13 } : null]} numberOfLines={1}>
            {title}
          </Text>
        </>
      )}
    </Tap>
  );
}

export type InputRef = ComponentRef<typeof TextInput>;

export function Input({ style, onFocus, onBlur, ...props }: TextInputProps & { ref?: Ref<InputRef> }) {
  const [focused, setFocused] = useState(false);
  const height = useControlHeight();
  return (
    <TextInput
      placeholderTextColor={colors.muted}
      selectionColor={colors.accent}
      {...(props.value ? {} : direction())}
      {...props}
      onFocus={(e) => {
        setFocused(true);
        onFocus?.(e);
      }}
      onBlur={(e) => {
        setFocused(false);
        onBlur?.(e);
      }}
      style={[
        styles.input,
        EASE as TextStyle,
        { minHeight: props.multiline ? 80 : height, borderColor: focused ? colors.accent : colors.border },
        style,
      ]}
    />
  );
}

/** A name above its field, and what to know about it. */
export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <View style={{ gap: 6 }}>
      <Text style={[type.secondary, font.medium, { color: colors.text }]}>{label}</Text>
      {children}
      {hint ? <Text style={type.small}>{hint}</Text> : null}
    </View>
  );
}

/** A button with only an icon; `title` is its name for screen readers. */
export function IconButton({
  icon,
  title,
  onPress,
  size = 40,
  color = colors.secondary,
  floating,
  disabled,
}: {
  icon: IconName;
  title: string;
  onPress: () => void;
  size?: number;
  color?: string;
  /** Lies on top of a picture, so it is glass. */
  floating?: boolean;
  disabled?: boolean;
}) {
  const box = { width: size, height: size, borderRadius: floating ? size / 2 : radius.md };
  return (
    <Tap
      title={title}
      onPress={onPress}
      disabled={disabled}
      hitSlop={6}
      look={({ pressed, hovered }) => [
        styles.center,
        box,
        { opacity: disabled ? 0.4 : pressed ? 0.7 : 1 },
        !floating && hovered ? { backgroundColor: colors.cardHi } : null,
      ]}
    >
      {floating ? (
        <Glass interactive style={[styles.center, box, { overflow: 'hidden' }]}>
          <Icon name={icon} color={colors.text} />
        </Glass>
      ) : (
        <Icon name={icon} color={color} />
      )}
    </Tap>
  );
}

/** One of a few choices, side by side. */
export function Segmented<T extends string>({
  options,
  value,
  onChange,
}: {
  options: ReadonlyArray<{ value: T; label: string }>;
  value: T;
  onChange: (value: T) => void;
}) {
  const height = useControlHeight();
  return (
    <View style={[styles.segments, { height }]}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <Tap
            key={o.value}
            title={o.label}
            selected={on}
            onPress={() => onChange(o.value)}
            look={({ hovered }) => [
              styles.segment,
              on ? { backgroundColor: colors.hover, borderColor: colors.border } : null,
              { opacity: hovered && !on ? 0.8 : 1 },
            ]}
          >
            <Text style={[styles.buttonText, { fontSize: 13, color: on ? colors.text : colors.muted }]}>{o.label}</Text>
          </Tap>
        );
      })}
    </View>
  );
}

export type Tone = 'neutral' | 'ok' | 'busy' | 'warn' | 'bad';
export const TONE: Record<Tone, { ink: string; soft: string }> = {
  neutral: { ink: colors.muted, soft: colors.cardHi },
  ok: { ink: colors.green, soft: colors.greenSoft },
  busy: { ink: colors.accent, soft: colors.accentSoft },
  warn: { ink: colors.amber, soft: colors.amberSoft },
  bad: { ink: colors.redText, soft: colors.redSoft },
};

export function Dot({ tone, size = 8 }: { tone: Tone; size?: number }) {
  return <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: TONE[tone].ink }} />;
}

/** A state in a word or two. */
export function Badge({ tone, children }: { tone: Tone; children: string }) {
  return (
    <View style={[styles.badge, { backgroundColor: TONE[tone].soft }]}>
      <Text style={[type.small, font.medium, { color: tone === 'neutral' ? colors.secondary : TONE[tone].ink }]}>
        {children}
      </Text>
    </View>
  );
}

/** A titled group of rows in one box. */
export function Section({
  title,
  hint,
  action,
  children,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <View style={{ gap: space.md }}>
      <View style={[styles.row, { justifyContent: 'space-between', minHeight: 28 }]}>
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={type.heading}>{title}</Text>
          {hint ? <Text style={type.small}>{hint}</Text> : null}
        </View>
        {action}
      </View>
      <View style={styles.group}>{children}</View>
    </View>
  );
}

/** One line of a Section: a name, its value, and maybe something to press. */
export function Row({
  label,
  detail,
  value,
  mono,
  first,
  children,
}: {
  label: string;
  detail?: string;
  value?: string;
  mono?: boolean;
  first?: boolean;
  children?: ReactNode;
}) {
  return (
    <View style={[styles.line, first ? null : styles.lineBorder]}>
      <View style={{ flexShrink: 1, flexGrow: children ? 1 : 0, gap: 2 }}>
        <Text style={[type.secondary, { color: detail ? colors.text : colors.secondary }, atStart()]}>{label}</Text>
        {detail ? <Text style={[type.small, atStart()]}>{detail}</Text> : null}
      </View>
      {value !== undefined ? (
        <Text selectable style={[mono ? type.mono : type.secondary, styles.value, atEnd()]}>
          {value}
        </Text>
      ) : null}
      {children}
    </View>
  );
}

/** Nothing here yet, and what will be. */
export function Empty({ icon, title, children }: { icon: IconName; title: string; children: string }) {
  return (
    <View style={styles.empty}>
      <Icon name={icon} size={20} color={colors.muted} />
      <Text style={[type.heading, { marginTop: space.sm }]}>{title}</Text>
      <Text style={[type.secondary, { textAlign: 'center', maxWidth: 360 }]}>{children}</Text>
    </View>
  );
}

export function Label({ children }: { children: ReactNode }) {
  return <Text style={type.heading}>{children}</Text>;
}

export function Muted({ children, selectable }: { children: ReactNode; selectable?: boolean }) {
  return (
    <Text style={type.secondary} selectable={selectable}>
      {children}
    </Text>
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <View style={styles.error} accessibilityLiveRegion="polite">
      <Text style={[type.secondary, { color: colors.redText }]}>{children}</Text>
    </View>
  );
}

export const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  content: {
    padding: space.lg,
    paddingBottom: space.xxl,
    gap: space.lg,
    width: '100%',
    maxWidth: 760,
    alignSelf: 'center',
  },
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: space.lg,
    gap: space.sm,
  },
  group: {
    backgroundColor: colors.card,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    overflow: 'hidden',
  },
  line: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.lg,
    minHeight: 48,
    paddingVertical: 10,
    paddingHorizontal: space.lg,
  },
  lineBorder: { borderTopWidth: 1, borderTopColor: colors.border },
  value: { color: colors.text, flexShrink: 1 },
  button: {
    flexDirection: 'row',
    gap: 8,
    borderRadius: radius.md,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  buttonText: { ...font.medium, fontSize: 14, lineHeight: 20, ...(Platform.OS === 'web' ? { userSelect: 'none' } : {}) },
  input: {
    ...font.regular,
    backgroundColor: colors.card,
    color: colors.text,
    borderWidth: 1,
    borderRadius: radius.md,
    paddingHorizontal: 12,
    paddingVertical: 8,
    fontSize: 16, // smaller makes iPhones zoom the page
    textAlignVertical: 'top',
  },
  segments: {
    flexDirection: 'row',
    padding: 3,
    gap: 2,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.bg,
  },
  segment: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.sm,
    borderWidth: 1,
    borderColor: 'transparent',
  },
  badge: { alignSelf: 'flex-start', borderRadius: radius.sm, paddingHorizontal: 8, paddingVertical: 2 },
  empty: { alignItems: 'center', gap: space.xs, paddingVertical: 48, paddingHorizontal: space.lg },
  error: {
    backgroundColor: colors.redSoft,
    borderRadius: radius.md,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  row: { flexDirection: 'row', gap: space.sm, alignItems: 'center' },
  center: { alignItems: 'center', justifyContent: 'center' },
});
