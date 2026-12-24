import { GlassView, isGlassEffectAPIAvailable, isLiquidGlassAvailable } from 'expo-glass-effect';
import type { ReactNode } from 'react';
import { Platform, StyleSheet, View, type StyleProp, type ViewStyle } from 'react-native';

import { glass } from './theme';
import { useReducedTransparency } from './useAccessibility';

/** Apple's Liquid Glass: iPhones and iPads with iOS 26 or newer. */
const LIQUID = Platform.OS === 'ios' && isLiquidGlassAvailable() && isGlassEffectAPIAvailable();

/** Browsers can blur what is behind; React Native has no name for that style. */
const BLUR = (Platform.OS === 'web'
  ? { backdropFilter: 'blur(18px) saturate(160%)', WebkitBackdropFilter: 'blur(18px) saturate(160%)' }
  : {}) as ViewStyle;

/**
 * A pane of glass for controls that float above content, never for the content
 * itself. Real Liquid Glass where the system has it, a blurred pane in browsers, a
 * tinted see-through one on Android, and a solid one for people who asked for that.
 */
export function Glass({
  children,
  style,
  interactive,
}: {
  children?: ReactNode;
  style?: StyleProp<ViewStyle>;
  /** It is itself pressed, so it may react to touch. */
  interactive?: boolean;
}) {
  const plain = useReducedTransparency();
  if (LIQUID && !plain) {
    return (
      <GlassView glassEffectStyle="regular" colorScheme="dark" isInteractive={interactive} style={style}>
        {children}
      </GlassView>
    );
  }
  return (
    <View style={[st.pane, plain ? { backgroundColor: glass.solid } : BLUR, style]}>{children}</View>
  );
}

const st = StyleSheet.create({
  pane: { backgroundColor: glass.tint, borderWidth: 1, borderColor: glass.border },
});
