import { useState } from 'react';
import { StyleSheet, View, type Animated } from 'react-native';

import { Icon } from './Icon';
import { Tap } from './Tap';
import { Water, type WATER } from './Water';

const SIZE = 84;

export interface TalkLook {
  colour: keyof typeof WATER;
  pace: number;
  busy: number;
}

/** The ball of water that starts and ends a conversation. */
export function TalkButton({
  title,
  icon,
  look,
  level,
  disabled,
  onPress,
}: {
  title: string;
  icon: 'mic' | 'sound';
  look: TalkLook;
  /** The voice, 0..1; the water vibrates with it. */
  level: Animated.Value;
  disabled?: boolean;
  onPress: () => void;
}) {
  const [touches, setTouches] = useState(0);
  return (
    <Tap
      title={title}
      disabled={disabled}
      onPress={() => {
        setTouches((n) => n + 1);
        onPress();
      }}
      look={({ pressed, hovered }) => [
        s.button,
        { opacity: disabled ? 0.4 : 1, transform: [{ scale: pressed ? 0.97 : hovered ? 1.02 : 1 }] },
      ]}
    >
      <Water size={SIZE} colour={look.colour} pace={look.pace} busy={look.busy} level={level} touches={touches} />
      <View style={{ zIndex: 1 }}>
        <Icon name={icon} size={28} color="#fff" />
      </View>
    </Tap>
  );
}

const s = StyleSheet.create({
  button: { width: SIZE, height: SIZE, borderRadius: SIZE / 2, alignItems: 'center', justifyContent: 'center' },
});
