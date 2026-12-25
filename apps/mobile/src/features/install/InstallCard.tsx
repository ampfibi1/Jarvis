import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { t } from '../../i18n/language';
import { getItem, setItem } from '../../services/secureStorage';
import { Button, Card, Row, Section, styles } from '../../ui/components';
import { type } from '../../ui/theme';
import { askInstall, useInstallWay } from './install';

const LATER = 'jarvis.install.later';

// The Home Screen icon of an iPhone is an app of its own: it does not know this pairing.
const shareSteps = () =>
  t('Tap Share, then "Add to Home Screen". Open JARVIS there and scan the QR code on your PC once more.');

/** Offered once on the first page; after "Not now" it stays in the settings. */
export function InstallCard() {
  const way = useInstallWay();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    void getItem(LATER)
      .then((v) => setOpen(v === null))
      .catch(() => undefined);
  }, []);
  if (!way || !open) return null;
  const close = () => {
    setOpen(false);
    void setItem(LATER, '1').catch(() => undefined);
  };
  return (
    <Card>
      <Text style={type.body}>{t('Get JARVIS as an app on this device')}</Text>
      <Text style={type.secondary}>
        {way === 'button' ? t('Your browser installs it. Nothing to download, no account.') : shareSteps()}
      </Text>
      <View style={styles.row}>
        <Button title={t('Not now')} variant="secondary" style={{ flex: 1 }} onPress={close} />
        {way === 'button' ? (
          <Button title={t('Install')} style={{ flex: 1 }} onPress={() => void askInstall()} />
        ) : null}
      </View>
    </Card>
  );
}

export function InstallSection() {
  const way = useInstallWay();
  if (!way) return null;
  return (
    <Section title={t('Install')}>
      <Row
        first
        label={t('Get JARVIS as an app on this device')}
        detail={way === 'button' ? t('Your browser installs it. Nothing to download, no account.') : shareSteps()}
      >
        {way === 'button' ? <Button title={t('Install')} small onPress={() => void askInstall()} /> : null}
      </Row>
    </Section>
  );
}
