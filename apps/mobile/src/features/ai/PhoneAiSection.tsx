import { useState } from 'react';
import { Linking, Text, View } from 'react-native';

import { Button, ErrorText, Input, Row, Section, styles } from '../../ui/components';
import { colors, space, type } from '../../ui/theme';
import { later, said, t } from '../../i18n/language';
import { removePhoneKey, savePhoneKey, SERVICES, usePhoneService, type Service } from './phoneAi';

const STEPS = later('Open the page, sign in, press "Create API key" and copy it. Then paste it here.');

/** Settings: an AI key of this device, for quick answers. */
export function PhoneAiSection() {
  const service = usePhoneService();
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const act = (what: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    what()
      .then(() => {
        setKey('');
        setOpen(false);
      })
      .catch((e: Error) => setError(said(e.message)))
      .finally(() => setBusy(false));
  };

  return (
    <Section
      title={t('Quick answers')}
      hint={t('With an AI key on this device, questions are answered without going through the PC')}
    >
      {service ? (
        <Row
          first
          label={SERVICES[service].name}
          detail={t('On. The key stays on this device; your PC and the relay never see it.')}
        >
          <Button title={t('Remove')} variant="danger" small busy={busy} onPress={() => act(removePhoneKey)} />
        </Row>
      ) : (
        <Row first label={t('Off')} detail={t('Work on the PC always uses the AI that is set up there')}>
          {open ? null : <Button title={t('Add a key')} variant="secondary" small onPress={() => setOpen(true)} />}
        </Row>
      )}
      {open && !service ? (
        <View style={{ padding: space.lg, gap: space.md, borderTopWidth: 1, borderTopColor: colors.border }}>
          <Text style={type.secondary}>{t(STEPS)}</Text>
          <View style={[styles.row, { flexWrap: 'wrap' }]}>
            {(Object.keys(SERVICES) as Service[]).map((s) => (
              <Button
                key={s}
                title={SERVICES[s].name}
                variant="secondary"
                small
                onPress={() => void Linking.openURL(SERVICES[s].page)}
              />
            ))}
          </View>
          <Input
            value={key}
            onChangeText={setKey}
            placeholder={t('Paste the key')}
            accessibilityLabel={t('Paste the key')}
            secureTextEntry
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="off"
          />
          <Text style={type.small}>
            {t('What you ask is then sent from this device to that AI service. Free keys: do not say anything secret.')}
          </Text>
          <ErrorText>{error}</ErrorText>
          <View style={styles.row}>
            <Button title={t('Cancel')} variant="secondary" style={{ flex: 1 }} onPress={() => setOpen(false)} />
            <Button
              title={t('Save')}
              style={{ flex: 1 }}
              busy={busy}
              disabled={!key.trim()}
              onPress={() => act(() => savePhoneKey(key))}
            />
          </View>
        </View>
      ) : null}
    </Section>
  );
}
