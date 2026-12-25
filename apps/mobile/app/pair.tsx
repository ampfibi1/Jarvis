import { useLocalSearchParams, useRouter } from 'expo-router';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from 'react-native';

import { PairForm } from '../src/features/pairing/PairForm';
import { pairTarget, type PairFields } from '../src/features/pairing/pairLink';
import { useLanguage } from '../src/i18n/language';
import { styles } from '../src/ui/components';
import { LanguageLine } from '../src/ui/LanguagePicker';
import { space } from '../src/ui/theme';

/**
 * Also reached by scanning the PC's QR code with the phone's own camera app:
 * jarvis://pair?k=... opens this screen. The user still taps Connect.
 */
export default function PairScreen() {
  useLanguage();
  const router = useRouter();
  const initial = pairTarget(useLocalSearchParams() as PairFields);
  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={st.page} keyboardShouldPersistTaps="handled">
        <View style={{ width: '100%', maxWidth: 400 }}>
          {/* The key: another link may be opened while this page is open already. */}
          <PairForm key={initial?.code} initial={initial} onPaired={() => router.replace('/home')} />
          <View style={{ marginTop: space.xl, marginHorizontal: -10 }}>
            <LanguageLine />
          </View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const st = StyleSheet.create({
  page: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', padding: space.xl },
});
