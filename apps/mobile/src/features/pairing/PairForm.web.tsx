import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { checkReachable } from '../../services/http';
import { Button, ErrorText, Field, Input } from '../../ui/components';
import { colors, space, type } from '../../ui/theme';
import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';
import { fieldsOf, pairTarget, type PairTarget } from './pairLink';
import { Notice, PairIntro, Step } from './PairIntro';
import { takePairingNotice } from './pairingState';
import { usePair } from './usePair';
import { codeFromHash, guessDeviceName } from './webPairing';

const fromHash = () => pairTarget(fieldsOf(window.location.hash.slice(1)), window.location.origin);

/**
 * In a browser. The page comes from the relay, and the QR code brought the PC's key and
 * the one-time code after the #; or it comes from the PC itself behind its owner's own
 * proxy, and then only the code is needed.
 */
export function PairForm({ onPaired }: { onPaired: () => void; initial?: PairTarget | null }) {
  const [target, setTarget] = useState(fromHash);
  const [code, setCode] = useState(() => codeFromHash(window.location.hash));
  const [name, setName] = useState(() => guessDeviceName(navigator.userAgent));
  const [fromPc, setFromPc] = useState<boolean | null>(target ? false : null);
  const [notice] = useState<string | null>(() => takePairingNotice());
  const { busy, error, setError, run } = usePair(onPaired);

  useEffect(() => {
    // The code works once, but it does not belong in the history either.
    const clear = () => window.history.replaceState(window.history.state, '', window.location.pathname);
    // A newer code opened in the same tab.
    const onHash = () => {
      const t = fromHash();
      const c = codeFromHash(window.location.hash);
      if (!t && !c) return;
      setTarget(t);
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
    if (target) return void run(target, name, 'Browser');
    if (code.length !== PAIR_CODE_LEN) return setError(`The pairing code has ${PAIR_CODE_LEN} characters.`);
    void run({ baseUrl: window.location.origin, code }, name, 'Browser');
  };

  if (!target && fromPc === null) return <ActivityIndicator color={colors.muted} />;

  if (!target && !fromPc) {
    return (
      <View style={{ gap: space.xl }}>
        <PairIntro title="Connect to your PC">Control your PC by voice. Nothing to install here, no account.</PairIntro>
        {notice ? <Notice>{notice}</Notice> : null}
        <View style={{ gap: space.lg }}>
          <Step n={1} title="Open JARVIS on your PC" state="now">
            <Text style={type.secondary}>It shows a QR code. If a device is paired already, press "Add another device".</Text>
          </Step>
          <Step n={2} title="Scan it with this device's camera" state="now">
            <Text style={type.secondary}>The link in the code opens this page again and connects it to your PC.</Text>
          </Step>
        </View>
      </View>
    );
  }

  return (
    <View style={{ gap: space.xl }}>
      <PairIntro title="Connect to this PC?">
        Only on a device that is yours. Whoever uses this browser can control the PC until you remove the device in the
        JARVIS window.
      </PairIntro>
      {notice ? <Notice>{notice}</Notice> : null}
      <View style={{ gap: space.lg }}>
        {target ? null : (
          <Field label="Pairing code">
            <Input
              value={code}
              onChangeText={(t) => setCode(cleanPairCode(t).slice(0, PAIR_CODE_LEN))}
              placeholder="8 characters"
              accessibilityLabel="Pairing code"
              autoCapitalize="characters"
              autoCorrect={false}
              onSubmitEditing={submit}
            />
          </Field>
        )}
        <Field label="Name of this device" hint="Shown in the JARVIS window, where you can remove it">
          <Input
            value={name}
            onChangeText={setName}
            maxLength={40}
            accessibilityLabel="Name of this device"
            onSubmitEditing={submit}
          />
        </Field>
        <ErrorText>{error}</ErrorText>
        <Button title="Connect" busy={busy} onPress={submit} />
      </View>
    </View>
  );
}
