import { Geist_400Regular } from '@expo-google-fonts/geist/400Regular';
import { Geist_500Medium } from '@expo-google-fonts/geist/500Medium';
import { GeistMono_400Regular } from '@expo-google-fonts/geist-mono/400Regular';
import { useFonts } from 'expo-font';
import { Stack, useRouter, useSegments } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useState } from 'react';
import { AppState, Platform, Text, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { setPairingStatus, usePairingStatus } from '../src/features/pairing/pairingState';
import { reconnectNow, refreshTasks, restoreSession } from '../src/services/session';
import { deleteOldRecordings } from '../src/services/upload';
import { store } from '../src/state/store';
import { IconButton } from '../src/ui/components';
import { loadPhoneKey } from '../src/features/ai/phoneAi';
import { useAppUpdates } from '../src/features/updates/appUpdate';
import { loadTalkSettings } from '../src/features/voice/talkSettings';
import { DialogHost } from '../src/ui/DialogHost';
import { fitAboveKeyboard } from '../src/ui/fitAboveKeyboard';
import { Mark } from '../src/ui/Icon';
import { Shell } from '../src/ui/Shell';
import { StatusLine } from '../src/ui/StatusHero';
import { StopButton } from '../src/ui/StopButton';
import { colors, font } from '../src/ui/theme';
import { useLayout } from '../src/ui/useLayout';
import '../src/features/install/install'; // the browser makes its offer only once, early
import { direction, isRtl, loadLanguage, t, useLanguage } from '../src/i18n/language';

const WEB = Platform.OS === 'web';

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
    <View style={{ paddingStart: 8 }}>
      <IconButton
        icon="back"
        title={t('Back')}
        color={colors.text}
        onPress={() => (router.canGoBack() ? router.back() : router.replace('/home'))}
      />
    </View>
  );
}

function HomeTitle() {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
      <Mark size={22} />
      <View>
        <Text style={{ ...font.medium, color: colors.text, fontSize: 15, lineHeight: 19, letterSpacing: 0.6 }}>JARVIS</Text>
        <StatusLine name={false} />
      </View>
    </View>
  );
}

/** The other two places, out of the way of the conversation. */
function HomeActions() {
  const router = useRouter();
  return (
    <View style={{ flexDirection: 'row', gap: 4, marginEnd: WEB ? 8 : 0 }}>
      <IconButton icon="history" title={t('History')} onPress={() => router.push('/history')} />
      <IconButton icon="settings" title={t('Settings')} onPress={() => router.push('/settings')} />
    </View>
  );
}

const webBack = WEB ? { headerLeft: () => <WebBack /> } : {};

export default function RootLayout() {
  const phone = useLayout() === 'phone';
  const segments = useSegments();
  useLanguage();
  useAppUpdates();
  const [chosen, setChosen] = useState(false);
  const [ready, fontError] = useFonts({ Geist_400Regular, Geist_500Medium, GeistMono_400Regular });

  useEffect(() => {
    void loadLanguage().finally(() => setChosen(true));
    restoreSession()
      .then((c) => setPairingStatus(c ? 'paired' : 'unpaired'))
      .catch(() => setPairingStatus('unpaired'));
    void deleteOldRecordings();

    // Coming back to the foreground: Android may have killed the socket silently.
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active' && store.getState().connection !== 'online') {
        reconnectNow();
        void refreshTasks();
      }
    });
    return () => sub.remove();
  }, []);

  useEffect(() => fitAboveKeyboard(), []);
  useEffect(() => {
    void loadPhoneKey();
    void loadTalkSettings();
  }, []);

  // The letters come with the app, so this is a moment; browsers show their own until then.
  if (!chosen || (!WEB && !ready && !fontError)) return <View style={{ flex: 1, backgroundColor: colors.bg }} />;

  const noPlaces = segments[0] === undefined || segments[0] === 'pair';
  return (
    <SafeAreaProvider>
      <View style={{ flex: 1, direction: isRtl() ? 'rtl' : 'ltr' }} {...direction()}>
        <StatusBar style="light" />
        <PairingGuard />
        <Shell hidden={noPlaces}>
          <Stack
            screenOptions={{
              headerShown: phone,
              headerStyle: { backgroundColor: colors.bg },
              headerShadowVisible: false,
              headerTitleStyle: { ...font.medium, fontSize: 16 } as { fontFamily?: string; fontSize?: number },
              headerTintColor: colors.text,
              contentStyle: { backgroundColor: colors.bg },
              // Beside a sidebar the page changes at once, as in any desktop program.
              animation: phone ? 'default' : 'none',
              headerRight: () => (
                <View style={{ marginEnd: WEB ? 12 : 0 }}>
                  <StopButton />
                </View>
              ),
            }}
          >
            <Stack.Screen name="index" options={{ headerShown: false }} />
            <Stack.Screen name="pair" options={{ title: '', headerShown: !WEB, headerRight: () => null }} />
            <Stack.Screen
              name="home"
              options={{
                title: 'JARVIS',
                headerTitle: () => <HomeTitle />,
                headerTitleAlign: 'left',
                headerBackVisible: false,
                headerRight: () => <HomeActions />,
              }}
            />
            <Stack.Screen name="task/[id]" options={{ title: t('Task'), ...webBack }} />
            <Stack.Screen name="screen" options={{ title: t('PC screen'), ...webBack }} />
            <Stack.Screen name="history" options={{ title: t('History'), ...webBack }} />
            <Stack.Screen name="settings" options={{ title: t('Settings'), ...webBack }} />
          </Stack>
        </Shell>
        <DialogHost />
      </View>
    </SafeAreaProvider>
  );
}
