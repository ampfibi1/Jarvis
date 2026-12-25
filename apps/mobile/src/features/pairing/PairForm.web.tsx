import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { checkReachable } from '../../services/http';
import { Button, ErrorText, Field, Input } from '../../ui/components';
import { colors, space, type } from '../../ui/theme';
import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';
import { fieldsOf, pairTarget, type PairTarget } from './pairLink';
import { Notice, PairIntro, Step } from './PairIntro';
import { takePairingNotice } from './pairingState';
import { QrScanner } from './QrScanner';
import { usePair } from './usePair';
import { codeFromHash, guessDeviceName } from './webPairing';
import { later, t } from '../../i18n/language';
import { useInstallWay } from '../install/install';

const OLD = later('This code comes from an older JARVIS on the PC. Install the newest version there, then scan again.');
const fromHash = () => pairTarget(fieldsOf(window.location.hash.slice(1)), window.location.origin);

/**
 * In a browser. The page comes from the relay, and the QR code brought the PC's key and
 * the one-time code after the #; or it comes from the PC itself behind its owner's own
 * proxy, and then only the code is needed.
 */
export function PairForm({ onPaired }: { onPaired: () => void; initial?: PairTarget | null }) {
  const [target, setTarget] = useState(fromHash);
  const [code, setCode] = useState(() => codeFromHash(window.location.hash));
  const [typed, setName] = useState<string | null>(null);
  const name = typed ?? guessDeviceName(navigator.userAgent);
  const [fromPc, setFromPc] = useState<boolean | null>(target ? false : null);
  const [notice] = useState<string | null>(() => takePairingNotice());
  const { busy, error, setError, run } = usePair(onPaired);
  const [scanning, setScanning] = useState(false);
  const install = useInstallWay();

  useEffect(() => {
    // The code works once, but it does not belong in the history either.
    const clear = () => window.history.replaceState(window.history.state, '', window.location.pathname);
    // A newer code opened in the same tab.
    const onHash = () => {
      const next = fromHash();
      const c = codeFromHash(window.location.hash);
      if (!next && !c) return;
      setTarget(next);
      setCode(c);
      setError(null);
      clear();
    };
    window.addEventListener('hashchange', onHash);
    // Not at once: the router writes the address again when it starts.
    const timer = setTimeout(clear, 500);
    return () => {
      clearTimeout(timer);
      window.removeEventListener('hashchange', onHash);
    };
  }, [setError]);

  useEffect(() => {
    if (fromPc === null) void checkReachable(window.location.origin).then(setFromPc);
  }, [fromPc]);

  const submit = () => {
    if (target) return void run(target, name, t('Browser'));
    if (code.length !== PAIR_CODE_LEN) return setError(t('The pairing code has {n} characters.', { n: PAIR_CODE_LEN }));
    void run({ baseUrl: window.location.origin, code }, name, t('Browser'));
  };

  const found = (next: PairTarget | 'old') => {
    setScanning(false);
    if (next === 'old') return setError(t(OLD));
    // This page may only talk to the address it came from.
    if (next.link?.relay !== window.location.origin) {
      return setError(t("This code belongs to another address. Scan it with the device's camera app instead."));
    }
    setError(null);
    setTarget(next);
    // Scanned here by the person, as in the Android app: nothing left to ask.
    void run(next, name, t('Browser'));
  };

  const scan = () => {
    setError(null);
    setScanning(true);
  };

  if (scanning) return <QrScanner onFound={found} onCancel={() => setScanning(false)} />;

  if (!target && fromPc === null) return <ActivityIndicator color={colors.muted} />;

  if (!target && !fromPc) {
    return (
      <View style={{ gap: space.xl }}>
        <PairIntro title={t('Connect to your PC')}>
          {t('Control your PC by voice. Nothing to install here, no account.')}
        </PairIntro>
        {notice ? <Notice>{notice}</Notice> : null}
        <View style={{ gap: space.lg }}>
          <Step n={1} title={t('Open JARVIS on your PC')} state="now">
            <Text style={type.secondary}>
              {t('It shows a QR code. If a device is paired already, press "Add another device".')}
            </Text>
          </Step>
          <Step n={2} title={t('Scan the code')} state="now">
            <View style={{ marginTop: space.sm }}>
              <Button title={t('Scan QR code')} onPress={scan} />
            </View>
          </Step>
        </View>
        <ErrorText>{error}</ErrorText>
      </View>
    );
  }

  return (
    <View style={{ gap: space.xl }}>
      <PairIntro title={t('Connect to this PC?')}>
        {t(
          'Only on a device that is yours. Whoever uses this browser can control the PC until you remove the device in the JARVIS window.',
        )}
      </PairIntro>
      {notice ? <Notice>{notice}</Notice> : null}
      <View style={{ gap: space.lg }}>
        {target ? null : (
          <Field label={t('Pairing code')}>
            <Input
              value={code}
              onChangeText={(t) => setCode(cleanPairCode(t).slice(0, PAIR_CODE_LEN))}
              placeholder={t('8 characters')}
              accessibilityLabel={t('Pairing code')}
              autoCapitalize="characters"
              autoCorrect={false}
              onSubmitEditing={submit}
            />
          </Field>
        )}
        <Field label={t('Name of this device')} hint={t('Shown in the JARVIS window, where you can remove it')}>
          <Input
            value={name}
            onChangeText={setName}
            maxLength={40}
            accessibilityLabel={t('Name of this device')}
            onSubmitEditing={submit}
          />
        </Field>
        <ErrorText>{error}</ErrorText>
        <Button title={t('Connect')} busy={busy} onPress={submit} />
        {error && target ? <Button title={t('Scan a code instead')} variant="ghost" onPress={scan} /> : null}
        {install === 'share' ? (
          <Text style={type.small}>
            {t(
              'Rather an icon on your Home Screen? Tap Share, then "Add to Home Screen", open JARVIS there and scan the code again.',
            )}
          </Text>
        ) : null}
      </View>
    </View>
  );
}
