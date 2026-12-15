import { CameraView, useCameraPermissions } from 'expo-camera';
import { useRef } from 'react';
import { Linking, Text, View } from 'react-native';

import { Button, Muted } from '../../ui/components';
import { colors } from '../../ui/theme';
import { PairTarget, parsePairLink } from './pairLink';

/** Full-width camera that reports the first valid JARVIS pairing QR code. */
export function QrScanner({
  onFound,
  onCancel,
}: {
  onFound: (t: PairTarget) => void;
  onCancel: () => void;
}) {
  const [permission, requestPermission] = useCameraPermissions();
  const done = useRef(false);

  if (!permission) return null;
  if (!permission.granted) {
    return (
      <View style={{ gap: 12 }}>
        <Muted>JARVIS needs the camera only to read the pairing QR code on your PC screen.</Muted>
        {permission.canAskAgain ? (
          <Button title="Allow camera" onPress={() => void requestPermission()} />
        ) : (
          <Button title="Open settings" onPress={() => void Linking.openSettings()} />
        )}
        <Button title="Cancel" variant="secondary" onPress={onCancel} />
      </View>
    );
  }
  return (
    <View style={{ gap: 12 }}>
      <View style={{ aspectRatio: 1, borderRadius: 12, overflow: 'hidden' }}>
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
      <Text style={{ color: colors.muted, textAlign: 'center' }}>
        Point the camera at the QR code in the JARVIS window on your PC.
      </Text>
      <Button title="Cancel" variant="secondary" onPress={onCancel} />
    </View>
  );
}
