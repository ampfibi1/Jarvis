import Constants from 'expo-constants';
import { useRouter } from 'expo-router';
import { ScrollView, View } from 'react-native';

import { setPairingStatus } from '../src/features/pairing/pairingState';
import { PROTOCOL_VERSION } from '../src/protocol/types';
import { currentCredential, deleteRoutine, describeError, describeRoute, reconnectNow, unpair } from '../src/services/session';
import { useAppState } from '../src/state/store';
import { Button, IconButton, Row, Section, styles } from '../src/ui/components';
import { confirm, notify } from '../src/ui/dialog';
import { PageHeader } from '../src/ui/Shell';
import { StatusHero, StatusLine } from '../src/ui/StatusHero';
import { space } from '../src/ui/theme';

export default function SettingsScreen() {
  const router = useRouter();
  const cred = currentCredential();
  const status = useAppState((s) => s.status);
  const routines = useAppState((s) => s.routines);
  useAppState((s) => s.connection); // describeRoute depends on it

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
        void unpair()
          .catch((e) => notify('The key could not be deleted', describeError(e)))
          .then(() => {
            setPairingStatus('unpaired');
            router.replace('/pair');
          });
      },
    );

  return (
    <View style={styles.screen}>
      <PageHeader title="Settings" />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={[styles.content, { gap: space.xxl, paddingTop: space.xl }]}>
        <StatusHero />
        <Section
          title="Paired PC"
          action={<Button title="Reconnect" icon="refresh" variant="secondary" small onPress={reconnectNow} />}
        >
          <Row first label="Connection">
            <StatusLine name={false} />
          </Row>
          <Row label="PC" value={cred?.agentName ?? '—'} />
          <Row label="Connected" value={describeRoute()} />
          {cred?.link ? <Row label="Encryption" value="End to end, only this device and the PC" /> : null}
          <Row label="This device" value={cred?.deviceName || '—'} />
          <Row label="Device id" value={cred?.deviceId ?? '—'} mono />
        </Section>

        <Section title="Routines" hint="Tasks you saved, to run again with one tap or by saying the name">
          {routines.length === 0 ? (
            <Row first label="No routines yet" detail='When a task went well, press "Save as routine" below its answer' />
          ) : null}
          {routines.map((r, i) => (
            <Row key={r.routine_id} first={i === 0} label={r.name} detail={r.steps.join(', then ')}>
              <IconButton icon="trash" title={`Delete ${r.name}`} size={36} onPress={() => onDelete(r.routine_id, r.name)} />
            </Row>
          ))}
        </Section>

        <Section title="About">
          <Row first label="App" value={Constants.expoConfig?.version ?? '?'} />
          {status?.version ? <Row label="PC program" value={`${status.version} (${status.adapter ?? '?'})`} /> : null}
          <Row label="Protocol" value={`v${PROTOCOL_VERSION}`} />
        </Section>

        <Section title="Remove">
          <Row first label="Unpair this device" detail="It can no longer see or control the PC until you pair it again">
            <Button title="Unpair" variant="danger" small onPress={onUnpair} />
          </Row>
        </Section>
      </ScrollView>
    </View>
  );
}
