import Constants from 'expo-constants';
import { useRouter } from 'expo-router';
import { ScrollView, Text, View } from 'react-native';

import { setPairingStatus } from '../src/features/pairing/pairingState';
import { PROTOCOL_VERSION } from '../src/protocol/types';
import {
  currentCredential,
  deleteRoutine,
  describeError,
  reconnectNow,
  unpair,
} from '../src/services/session';
import { useAppState } from '../src/state/store';
import { Button, Card, Label, Muted, styles } from '../src/ui/components';
import { ConnectionBadge } from '../src/ui/ConnectionBadge';
import { confirm, notify } from '../src/ui/dialog';

export default function SettingsScreen() {
  const router = useRouter();
  const cred = currentCredential();
  const status = useAppState((s) => s.status);

  const routines = useAppState((s) => s.routines);

  const onDelete = (id: number, name: string) =>
    confirm('Delete this routine?', `"${name}" is removed from the PC.`, 'Delete', () => {
      void deleteRoutine(id).catch((e) => notify('Not deleted', describeError(e)));
    });

  const onUnpair = () =>
    confirm(
      'Unpair this device?',
      'The key is deleted from this device. Also press Remove next to it in the JARVIS window on the PC, so it can never be used again.',
      'Unpair',
      () => {
        void unpair().then(() => {
          setPairingStatus('unpaired');
          router.replace('/pair');
        });
      },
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
        <Label>Routines</Label>
        {routines.length === 0 ? (
          <Muted>When a task went well, press "Save as routine" below its answer.</Muted>
        ) : null}
        {routines.map((r) => (
          <View key={r.routine_id} style={[styles.row, { justifyContent: 'space-between' }]}>
            <View style={{ flex: 1 }}>
              <Text style={styles.text}>{r.name}</Text>
              <Muted>{r.steps.join(' · ')}</Muted>
            </View>
            <Button title="Delete" variant="secondary" onPress={() => onDelete(r.routine_id, r.name)} />
          </View>
        ))}
      </Card>
      <Card>
        <Label>About</Label>
        <Muted>App {Constants.expoConfig?.version ?? '?'} · protocol v{PROTOCOL_VERSION}</Muted>
        {status?.version ? <Muted>PC agent {status.version} ({status.adapter ?? '?'})</Muted> : null}
      </Card>
      <Button title="Unpair" variant="secondary" onPress={onUnpair} />
    </ScrollView>
  );
}
