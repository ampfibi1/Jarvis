import Constants from 'expo-constants';
import { useState } from 'react';
import { Linking, Text, View } from 'react-native';

import { t } from '../../i18n/language';
import { Button, Card, Row, styles } from '../../ui/components';
import { type } from '../../ui/theme';
import { startNow, useBigUpdate, useSmallUpdate } from './appUpdate';

const get = (url: string) => void Linking.openURL(url).catch(() => undefined);
const how = () => t('Your browser downloads it. Then open the file and press Update. Your pairing stays.');

/** On the first page, only for a version that has to be installed. */
export function UpdateCard() {
  const big = useBigUpdate();
  const [closed, setClosed] = useState('');
  if (!big || closed === big.version) return null;
  return (
    <Card>
      <Text style={type.body}>{t('JARVIS {version} is here', { version: big.version })}</Text>
      <Text style={type.secondary}>{how()}</Text>
      <View style={styles.row}>
        <Button title={t('Not now')} variant="secondary" style={{ flex: 1 }} onPress={() => setClosed(big.version)} />
        <Button title={t('Update')} style={{ flex: 1 }} onPress={() => get(big.url)} />
      </View>
    </Card>
  );
}

/** The version of this app, in the settings. */
export function AppVersionRow() {
  const big = useBigUpdate();
  const small = useSmallUpdate();
  const version = Constants.expoConfig?.version ?? '?';
  if (big) {
    return (
      <Row first label={`${t('App')} ${version}`} detail={t('JARVIS {version} is here', { version: big.version })}>
        <Button title={t('Update')} small onPress={() => get(big.url)} />
      </Row>
    );
  }
  if (small) {
    return (
      <Row first label={`${t('App')} ${version}`} detail={t('A small update is ready. It starts the next time you open JARVIS.')}>
        <Button title={t('Use it now')} variant="secondary" small onPress={startNow} />
      </Row>
    );
  }
  return <Row first label={t('App')} value={version} />;
}
