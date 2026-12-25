import { useState } from 'react';
import { Text, View } from 'react-native';

import { AgentRequestError } from '../../services/agentClient';
import { describeError, openAiSetup } from '../../services/session';
import { Button, Card, ErrorText, styles } from '../../ui/components';
import { type } from '../../ui/theme';
import { t } from '../../i18n/language';

/** Opens the AI page on the PC. The key is typed there: it never touches the phone. */
export function TurnOnAi({ onClose }: { onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const open = async () => {
    setBusy(true);
    setError(null);
    try {
      await openAiSetup();
      setOpened(true);
    } catch (e) {
      // The PC answered, but it is older or runs without its window.
      const answered = e instanceof AgentRequestError && e.event !== null;
      setError(answered ? t('Open the JARVIS window on your PC and turn on AI there.') : describeError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <Text style={type.body} accessibilityLiveRegion="polite">
        {opened
          ? t('Go on at your PC. This closes by itself.')
          : t('To talk to JARVIS, turn on free AI. It takes about 2 minutes on your PC.')}
      </Text>
      <ErrorText>{error}</ErrorText>
      <View style={styles.row}>
        <Button title={opened ? t('Close') : t('Not now')} variant="secondary" style={{ flex: 1 }} onPress={onClose} />
        {opened ? null : <Button title={t('Turn on')} style={{ flex: 1 }} busy={busy} onPress={() => void open()} />}
      </View>
    </Card>
  );
}
