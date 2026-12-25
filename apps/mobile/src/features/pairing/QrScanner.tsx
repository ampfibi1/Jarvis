import { CameraView, useCameraPermissions } from 'expo-camera';
import { useRef } from 'react';
import { Linking, Text, View } from 'react-native';

import { Button, Muted } from '../../ui/components';
import { colors, radius, space, type } from '../../ui/theme';
import { parsePairLink, type PairTarget } from './pairLink';
import { t } from '../../i18n/language';

/** Full-width camera that reports the first valid JARVIS pairing QR code. */
export function QrScanner({
  onFound,
  onCancel,
}: {
  onFound: (t: PairTarget | 'old') => void;
  onCancel: () => void;
}) {
  const [permission, requestPermission] = useCameraPermissions();
  const done = useRef(false);

  if (!permission) return null;
  if (!permission.granted) {
    return (
      <View style={{ gap: space.lg }}>
        <Muted>{t('JARVIS needs the camera only to read the pairing QR code on your PC screen.')}</Muted>
        {permission.canAskAgain ? (
          <Button title={t('Allow camera')} onPress={() => void requestPermission()} />
        ) : (
          <Button title={t('Open settings')} onPress={() => void Linking.openSettings()} />
        )}
        <Button title={t('Cancel')} variant="secondary" onPress={onCancel} />
      </View>
    );
  }
  return (
    <View style={{ gap: space.lg }}>
      <View style={{ aspectRatio: 1, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, overflow: 'hidden' }}>
        <CameraView
          style={{ flex: 1 }}
          facing="back"
          barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
          onBarcodeScanned={({ data }) => {
            if (done.current) return;
            const t = parsePairLink(data);
            if (t) {
              done.current = true;
              onFound(t);
            }
          }}
        />
      </View>
      <Text style={[type.secondary, { textAlign: 'center' }]}>
        {t('Point the camera at the QR code in the JARVIS window on your PC')}
      </Text>
      <Button title={t('Cancel')} variant="secondary" onPress={onCancel} />
    </View>
  );
}
