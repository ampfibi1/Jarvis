import Constants from 'expo-constants';
import { useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { Button, ErrorText, Field, Input } from '../../ui/components';
import { colors, space, type } from '../../ui/theme';
import { Notice, PairIntro, Step } from './PairIntro';
import type { PairTarget } from './pairLink';
import { takePairingNotice } from './pairingState';
import { QrScanner } from './QrScanner';
import { usePair } from './usePair';
import { later, t } from '../../i18n/language';

const OLD = later('This code comes from an older JARVIS on the PC. Install the newest version there, then scan again.');

/**
 * Pairing on the phone: scan the QR code in the PC's JARVIS window. That is all.
 * `initial`: a link was opened instead of scanned, so ask before connecting.
 */
export function PairForm({ onPaired, initial }: { onPaired: () => void; initial?: PairTarget | null }) {
  const [scanning, setScanning] = useState(false);
  const [asked, setAsked] = useState<PairTarget | null>(initial ?? null);
  const [typed, setName] = useState<string | null>(null);
  const name = typed ?? Constants.deviceName ?? t('My phone');
  const [notice] = useState<string | null>(() => takePairingNotice());
  const { busy, error, setError, run } = usePair(onPaired);

  const scan = () => {
    setError(null);
    setAsked(null);
    setScanning(true);
  };

  if (scanning) {
    return (
      <QrScanner
        onFound={(found) => {
          setScanning(false);
          if (found === 'old') setError(t(OLD));
          else void run(found, name, t('My phone'));
        }}
        onCancel={() => setScanning(false)}
      />
    );
  }

  if (busy) {
    return (
      <View style={{ gap: space.xl }}>
        <PairIntro title={t('Connecting…')}>{t('Making a secure connection to your PC.')}</PairIntro>
        <ActivityIndicator color={colors.muted} />
      </View>
    );
  }

  if (asked) {
    return (
      <View style={{ gap: space.xl }}>
        <PairIntro title={t('Connect to this PC?')}>
          {t('Go on only if you just opened the code in the JARVIS window on your own PC.')}
        </PairIntro>
        <ErrorText>{error}</ErrorText>
        <View style={{ gap: space.md }}>
          <Button title={t('Connect')} onPress={() => void run(asked, name, t('My phone'))} />
          <Button title={t('Scan a code instead')} variant="ghost" onPress={scan} />
        </View>
      </View>
    );
  }

  return (
    <View style={{ gap: space.xl }}>
      <PairIntro title={t('Connect to your PC')}>
        {t('Control your PC by voice. Nothing else to install, no account.')}
      </PairIntro>
      {notice ? <Notice>{notice}</Notice> : null}
      <View style={{ gap: space.lg }}>
        <Step n={1} title={t('Open JARVIS on your PC')} state="now">
          <Text style={type.secondary}>
            {t('It shows a QR code. If a phone is paired already, press "Add another device".')}
          </Text>
        </Step>
        <Step n={2} title={t('Scan the code')} state="now">
          <View style={{ marginTop: space.sm }}>
            <Button title={t('Scan QR code')} onPress={scan} />
          </View>
        </Step>
      </View>
      <ErrorText>{error}</ErrorText>
      <Field label={t('Name of this phone')} hint={t('Shown in the JARVIS window, where you can remove it')}>
        <Input value={name} onChangeText={setName} maxLength={40} accessibilityLabel={t('Name of this phone')} />
      </Field>
    </View>
  );
}
