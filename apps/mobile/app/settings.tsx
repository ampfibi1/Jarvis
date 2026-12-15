import Constants from 'expo-constants';
import { useRouter } from 'expo-router';
import { Alert, ScrollView, Text } from 'react-native';

import { setPairingStatus } from '../src/features/pairing/pairingState';
import { PROTOCOL_VERSION } from '../src/protocol/types';
import { currentCredential, reconnectNow, unpair } from '../src/services/session';
import { useAppState } from '../src/state/store';
import { Button, Card, Label, Muted, styles } from '../src/ui/components';
import { ConnectionBadge } from '../src/ui/ConnectionBadge';

export default function SettingsScreen() {
  const router = useRouter();
  const cred = currentCredential();
  const status = useAppState((s) => s.status);

  const onUnpair = () =>
    Alert.alert(
      'Unpair this phone?',
      'The key is deleted from this phone. Also press Remove next to this phone in the JARVIS window on the PC, so it can never be used again.',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Unpair',
          style: 'destructive',
          onPress: async () => {
            await unpair();
            setPairingStatus('unpaired');
            router.replace('/pair');
          },
        },
      ],
    );

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <ConnectionBadge />
      <Card>
        <Label>Paired PC</Label>
        <Text style={styles.text} selectable>
          {cred?.baseUrl ?? '—'}
        </Text>
        <Muted>Agent: {cred?.agentName ?? '—'}</Muted>
        <Muted>This device: {cred?.deviceName || '—'}</Muted>
        <Muted selectable>Device id: {cred?.deviceId ?? '—'}</Muted>
        <Button title="Reconnect now" variant="secondary" onPress={reconnectNow} />
      </Card>
      <Card>
        <Label>About</Label>
        <Muted>App {Constants.expoConfig?.version ?? '?'} · protocol v{PROTOCOL_VERSION}</Muted>
        {status?.version ? <Muted>PC agent {status.version} ({status.adapter ?? '?'})</Muted> : null}
      </Card>
      <Button title="Unpair" variant="danger" onPress={onUnpair} />
    </ScrollView>
  );
}
