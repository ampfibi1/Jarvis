import { ScrollView, View } from 'react-native';

import { ScreenPanel } from '../src/features/screen/ScreenPanel';
import { styles } from '../src/ui/components';
import { KeyboardRoom } from '../src/ui/KeyboardRoom';
import { PageHeader } from '../src/ui/Shell';
import { StatusHero, StatusLine } from '../src/ui/StatusHero';
import { space } from '../src/ui/theme';
import { useLayout } from '../src/ui/useLayout';
import { t, useLanguage } from '../src/i18n/language';

export default function ScreenScreen() {
  useLanguage();
  const layout = useLayout();
  const desktop = layout === 'desktop';
  return (
    <KeyboardRoom style={styles.screen}>
      <PageHeader title={t('PC screen')}>
        {layout === 'tablet' ? (
          <View style={{ marginRight: space.sm }}>
            <StatusLine />
          </View>
        ) : null}
      </PageHeader>
      {desktop ? (
        <ScrollView
          contentContainerStyle={[styles.content, { maxWidth: 1440, padding: space.xl }]}
          keyboardShouldPersistTaps="handled"
        >
          <StatusHero />
          <ScreenPanel />
        </ScrollView>
      ) : (
        // The picture stays in its place; ScreenPanel scrolls what is under it.
        <View style={[styles.content, { flex: 1, minHeight: 0, paddingBottom: 0, gap: space.md }]}>
          {layout === 'phone' ? <StatusLine /> : null}
          <StatusHero />
          <ScreenPanel />
        </View>
      )}
    </KeyboardRoom>
  );
}
