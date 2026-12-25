import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native';

import { ScreenPanel } from '../src/features/screen/ScreenPanel';
import { styles } from '../src/ui/components';
import { PageHeader } from '../src/ui/Shell';
import { StatusHero, StatusLine } from '../src/ui/StatusHero';
import { space } from '../src/ui/theme';
import { useLayout } from '../src/ui/useLayout';
import { t, useLanguage } from '../src/i18n/language';

export default function ScreenScreen() {
  useLanguage();
  // While a finger is on the touchpad, the page must not scroll under it.
  const [padActive, setPadActive] = useState(false);
  const layout = useLayout();
  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <PageHeader title={t('PC screen')}>
        {layout === 'tablet' ? (
          <View style={{ marginRight: space.sm }}>
            <StatusLine />
          </View>
        ) : null}
      </PageHeader>
      <ScrollView
        contentContainerStyle={[styles.content, layout === 'desktop' ? { maxWidth: 1440, padding: space.xl } : null]}
        keyboardShouldPersistTaps="handled"
        scrollEnabled={!padActive}
      >
        {layout === 'phone' ? <StatusLine /> : null}
        <StatusHero />
        <ScreenPanel onTouchpadActive={setPadActive} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
