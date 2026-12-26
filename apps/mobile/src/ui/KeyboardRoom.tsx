import { useRef, useState, type ComponentRef, type ReactNode } from 'react';
import { KeyboardAvoidingView, Platform, View, type StyleProp, type ViewStyle } from 'react-native';

/**
 * A page that ends where the keyboard of the phone begins, so that what is written stays
 * in sight. A browser page is made smaller as a whole instead (see fitAboveKeyboard).
 */
export function KeyboardRoom({ style, children }: { style?: StyleProp<ViewStyle>; children: ReactNode }) {
  const page = useRef<ComponentRef<typeof View>>(null);
  const [top, setTop] = useState(0); // below the header: the keyboard is counted from the screen
  if (Platform.OS === 'web') return <View style={style}>{children}</View>;
  return (
    <View
      ref={page}
      collapsable={false}
      style={style}
      onLayout={() => page.current?.measureInWindow((_x, y) => setTop(y))}
    >
      <KeyboardAvoidingView style={{ flex: 1 }} behavior="padding" keyboardVerticalOffset={top}>
        {children}
      </KeyboardAvoidingView>
    </View>
  );
}
