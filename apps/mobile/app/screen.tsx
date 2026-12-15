import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView } from 'react-native';

import { ScreenPanel } from '../src/features/screen/ScreenPanel';
import { styles } from '../src/ui/components';
import { ConnectionBadge } from '../src/ui/ConnectionBadge';

export default function ScreenScreen() {
  // While a finger is on the touchpad, the page must not scroll under it.
  const [padActive, setPadActive] = useState(false);
  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        scrollEnabled={!padActive}
      >
        <ConnectionBadge />
        <ScreenPanel onTouchpadActive={setPadActive} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
