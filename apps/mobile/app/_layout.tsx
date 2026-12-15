import { Stack, useRouter, useSegments } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { AppState } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { setPairingStatus, usePairingStatus } from '../src/features/pairing/pairingState';
import { reconnectNow, refreshTasks, restoreSession } from '../src/services/session';
import { store } from '../src/state/store';
import { StopButton } from '../src/ui/StopButton';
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
          headerStyle: { backgroundColor: colors.card },
          headerTintColor: colors.text,
          contentStyle: { backgroundColor: colors.bg },
          headerRight: () => <StopButton compact />,
        }}
      >
        <Stack.Screen name="index" options={{ headerShown: false }} />
        <Stack.Screen name="pair" options={{ title: 'Pair with your PC', headerRight: () => null }} />
        <Stack.Screen
          name="home"
          options={{ title: 'JARVIS', headerBackVisible: false, headerRight: () => null }}
        />
        <Stack.Screen name="task/[id]" options={{ title: 'Task' }} />
        <Stack.Screen name="screen" options={{ title: 'PC screen' }} />
        <Stack.Screen name="history" options={{ title: 'History' }} />
        <Stack.Screen name="settings" options={{ title: 'Settings' }} />
      </Stack>
    </SafeAreaProvider>
  );
}
