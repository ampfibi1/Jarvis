import { useRouter } from 'expo-router';
import { KeyboardAvoidingView, Platform, ScrollView } from 'react-native';

import { PairForm } from '../src/features/pairing/PairForm';
import { styles } from '../src/ui/components';

export default function PairScreen() {
  const router = useRouter();
  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <PairForm onPaired={() => router.replace('/home')} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
