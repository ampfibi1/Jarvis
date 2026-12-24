import { Stack, useRouter, useSegments } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { AppState, Platform, Pressable, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { setPairingStatus, usePairingStatus } from '../src/features/pairing/pairingState';
import { reconnectNow, refreshTasks, restoreSession } from '../src/services/session';
import { store } from '../src/state/store';
import { StopButton } from '../src/ui/StopButton';
import { IconButton } from '../src/ui/components';
import { Icon } from '../src/ui/Icon';
import { colors } from '../src/ui/theme';

/** If the PC stops accepting this phone, leave whatever screen is open for pairing. */
function PairingGuard() {
  const status = usePairingStatus();
  const segments = useSegments();
  const router = useRouter();
  const onPair = segments[0] === 'pair';
  useEffect(() => {
    if (status === 'unpaired' && !onPair && segments.length > 0) router.replace('/pair');
  }, [status, onPair, segments.length, router]);
  return null;
}

/** After a reload in a browser there is no earlier screen, so Back must still lead home. */
function WebBack() {
  const router = useRouter();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel="Back"
      onPress={() => (router.canGoBack() ? router.back() : router.replace('/home'))}
      hitSlop={8}
      style={{ paddingHorizontal: 16, paddingVertical: 6 }}
    >
      <Icon name="back" size={26} />
    </Pressable>
  );
}

/** The other two places, out of the way of the conversation. */
function HomeActions() {
  const router = useRouter();
  return (
    <View style={{ flexDirection: 'row', gap: 10, marginRight: Platform.OS === 'web' ? 16 : 0 }}>
      <IconButton icon="history" title="History" size={40} onPress={() => router.push('/history')} />
      <IconButton icon="settings" title="Settings" size={40} onPress={() => router.push('/settings')} />
    </View>
  );
}

const webBack = Platform.OS === 'web' ? { headerLeft: () => <WebBack /> } : {};

export default function RootLayout() {
  useEffect(() => {
    restoreSession()
      .then((c) => setPairingStatus(c ? 'paired' : 'unpaired'))
      .catch(() => setPairingStatus('unpaired'));

    // Coming back to the foreground: Android may have killed the socket silently.
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active' && store.getState().connection !== 'online') {
        reconnectNow();
        void refreshTasks();
      }
    });
    return () => sub.remove();
  }, []);

  return (
    <SafeAreaProvider>
      <StatusBar style="light" />
      <PairingGuard />
      <Stack
        screenOptions={{
          headerStyle: { backgroundColor: colors.bg },
          headerShadowVisible: false,
          headerTitleStyle: { fontWeight: '700' },
          headerTintColor: colors.text,
          contentStyle: { backgroundColor: colors.bg },
          headerRight: () => (
            <View style={{ marginRight: Platform.OS === 'web' ? 12 : 0 }}>
              <StopButton compact />
            </View>
          ),
        }}
      >
        <Stack.Screen name="index" options={{ headerShown: false }} />
        <Stack.Screen name="pair" options={{ title: 'Pair with your PC', headerRight: () => null }} />
        <Stack.Screen
          name="home"
          options={{ title: 'JARVIS', headerBackVisible: false, headerRight: () => <HomeActions /> }}
        />
        <Stack.Screen name="task/[id]" options={{ title: 'Task', ...webBack }} />
        <Stack.Screen name="screen" options={{ title: 'PC screen', ...webBack }} />
        <Stack.Screen name="history" options={{ title: 'History', ...webBack }} />
        <Stack.Screen name="settings" options={{ title: 'Settings', ...webBack }} />
      </Stack>
    </SafeAreaProvider>
  );
}
