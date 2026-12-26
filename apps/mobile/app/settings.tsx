import Constants from 'expo-constants';
import { useRouter } from 'expo-router';
import { ScrollView, View } from 'react-native';

import { PhoneAiSection } from '../src/features/ai/PhoneAiSection';
import { setPairingStatus } from '../src/features/pairing/pairingState';
import { TalkSection } from '../src/features/voice/TalkSection';
import { PROTOCOL_VERSION } from '../src/protocol/types';
import { currentCredential, deleteRoutine, describeError, describeRoute, reconnectNow, unpair } from '../src/services/session';
import { useAppState } from '../src/state/store';
import { Button, IconButton, Row, Section, styles } from '../src/ui/components';
import { confirm, notify } from '../src/ui/dialog';
import { InstallSection } from '../src/features/install/InstallCard';
import { LanguageRows } from '../src/ui/LanguagePicker';
import { PageHeader } from '../src/ui/Shell';
import { StatusHero, StatusLine } from '../src/ui/StatusHero';
import { space } from '../src/ui/theme';
import { said, t, useLanguage } from '../src/i18n/language';

export default function SettingsScreen() {
  useLanguage();
  const router = useRouter();
  const cred = currentCredential();
  const status = useAppState((s) => s.status);
  const routines = useAppState((s) => s.routines);
  useAppState((s) => s.connection); // describeRoute depends on it

  const onDelete = (id: number, name: string) =>
    confirm(t('Delete this routine?'), t('"{name}" is removed from the PC.', { name }), t('Delete'), () => {
      void deleteRoutine(id).catch((e) => notify(t('Not deleted'), describeError(e)));
    });

  const onUnpair = () =>
    confirm(
      t('Unpair this device?'),
      t(
        'The key is deleted from this device. Also press Remove next to it in the JARVIS window on the PC, so it can never be used again.',
      ),
      t('Unpair'),
      () => {
        void unpair()
          .catch((e) => notify(t('The key could not be deleted'), describeError(e)))
          .then(() => {
            setPairingStatus('unpaired');
            router.replace('/pair');
          });
      },
    );

  return (
    <View style={styles.screen}>
      <PageHeader title={t('Settings')} />
      <ScrollView
        style={{ flex: 1 }}
        contentContainerStyle={[styles.content, { gap: space.xxl, paddingTop: space.xl }]}
      >
        <StatusHero />
        <Section title={t('Language')} hint={t('What JARVIS listens for, answers in and shows on this device')}>
          <LanguageRows />
        </Section>
        <TalkSection />
        <PhoneAiSection />
        <Section
          title={t('Paired PC')}
          action={<Button title={t('Reconnect')} icon="refresh" variant="secondary" small onPress={reconnectNow} />}
        >
          <Row first label={t('Connection')}>
            <StatusLine name={false} />
          </Row>
          <Row label={t('PC')} value={cred?.agentName ?? '—'} />
          <Row label={t('Connected')} value={describeRoute()} />
          {cred?.link ? <Row label={t('Encryption')} value={t('End to end, only this device and the PC')} /> : null}
          <Row label={t('This device')} value={cred?.deviceName || '—'} />
          <Row label={t('Device id')} value={cred?.deviceId ?? '—'} mono />
        </Section>

        <InstallSection />

        <Section title={t('Routines')} hint={t('Tasks you saved, to run again with one tap or by saying the name')}>
          {routines.length === 0 ? (
            <Row
              first
              label={t('No routines yet')}
              detail={t('When a task went well, press "Save as routine" below its answer')}
            />
          ) : null}
          {routines.map((r, i) => (
            <Row key={r.routine_id} first={i === 0} label={r.name} detail={r.steps.map(said).join(t(', then '))}>
              <IconButton
                icon="trash"
                title={t('Delete {name}', { name: r.name })}
                size={36}
                onPress={() => onDelete(r.routine_id, r.name)}
              />
            </Row>
          ))}
        </Section>

        <Section title={t('About')}>
          <Row first label={t('App')} value={Constants.expoConfig?.version ?? '?'} />
          {status?.version ? (
            <Row label={t('PC program')} value={`${status.version} (${status.adapter ?? '?'})`} />
          ) : null}
          <Row label={t('Protocol')} value={`v${PROTOCOL_VERSION}`} />
        </Section>

        <Section title={t('Remove')}>
          <Row
            first
            label={t('Unpair this device')}
            detail={t('It can no longer see or control the PC until you pair it again')}
          >
            <Button title={t('Unpair')} variant="danger" small onPress={onUnpair} />
          </Row>
        </Section>
      </ScrollView>
    </View>
  );
}
