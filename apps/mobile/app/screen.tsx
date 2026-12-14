import { KeyboardAvoidingView, Platform, ScrollView } from 'react-native';

import { ScreenPanel } from '../src/features/screen/ScreenPanel';
import { styles } from '../src/ui/components';
import { ConnectionBadge } from '../src/ui/ConnectionBadge';

export default function ScreenScreen() {
  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <ConnectionBadge />
        <ScreenPanel />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
