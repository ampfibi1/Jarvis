import type { ReactNode } from 'react';
import { Pressable, type PressableProps, type StyleProp, type ViewStyle } from 'react-native';

import { EASE } from './theme';

export interface Touch {
  pressed: boolean;
  /** The mouse is on it; never true on a touch screen. */
  hovered: boolean;
}

/** Everything that can be pressed: names itself to screen readers and reacts to the mouse. */
export function Tap({
  title,
  look,
  children,
  role = 'button',
  selected,
  ...rest
}: Omit<PressableProps, 'style' | 'children' | 'role'> & {
  title: string;
  look: (touch: Touch) => StyleProp<ViewStyle>;
  children: ReactNode | ((touch: Touch) => ReactNode);
  role?: 'button' | 'link' | 'tab' | 'radio';
  selected?: boolean;
}) {
  const touch = (s: { pressed: boolean }): Touch => ({
    pressed: s.pressed,
    hovered: Boolean((s as { hovered?: boolean }).hovered) && !rest.disabled,
  });
  return (
    <Pressable
      accessibilityRole={role}
      accessibilityLabel={title}
      accessibilityState={{
        disabled: Boolean(rest.disabled),
        ...(selected === undefined ? {} : role === 'radio' ? { checked: selected } : { selected }),
      }}
      {...rest}
      style={(s) => [EASE, look(touch(s))]}
    >
      {typeof children === 'function' ? (s) => children(touch(s)) : children}
    </Pressable>
  );
}
