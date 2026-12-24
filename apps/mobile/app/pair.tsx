import { useLocalSearchParams, useRouter } from 'expo-router';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from 'react-native';

import { PairForm } from '../src/features/pairing/PairForm';
import { pairTargetFromParams } from '../src/features/pairing/pairLink';
import { styles } from '../src/ui/components';
import { space } from '../src/ui/theme';

/**
 * Also reached by scanning the PC's QR code with the phone's own camera app:
 * jarvis://pair?u=...&c=... opens this screen with the address and code filled
 * in. The user still taps Pair to confirm.
 */
export default function PairScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ u?: string; c?: string }>();
  const initial = pairTargetFromParams(params.u, params.c);
  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={st.page} keyboardShouldPersistTaps="handled">
        <View style={{ width: '100%', maxWidth: 400 }}>
          <PairForm initial={initial} onPaired={() => router.replace('/home')} />
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const st = StyleSheet.create({
  page: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', padding: space.xl },
});
