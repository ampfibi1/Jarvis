import { Redirect } from 'expo-router';
import { ActivityIndicator, View } from 'react-native';

import { usePairingStatus } from '../src/features/pairing/pairingState';
import { colors } from '../src/ui/theme';

export default function Index() {
  const status = usePairingStatus();
  if (status === 'unknown') {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.bg }}>
        <ActivityIndicator color={colors.accent} />
      </View>
    );
  }
  return <Redirect href={status === 'paired' ? '/home' : '/pair'} />;
}
