import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { saveCredential } from '../../services/credentials';
import { HttpError, pair } from '../../services/http';
import { startSession } from '../../services/session';
import { Button, ErrorText, Field, Input } from '../../ui/components';
import { space, type } from '../../ui/theme';
import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';
import type { PairTarget } from './pairLink';
import { Notice, PairIntro } from './PairIntro';
import { setPairingStatus, takePairingNotice } from './pairingState';
import { codeFromHash, guessDeviceName } from './webPairing';

function explain(e: unknown): string {
  if (e instanceof HttpError && (e.status === 401 || e.code === 'PAIRING_FAILED')) {
    return 'The code was wrong or expired. Press "New code" on the PC and try again.';
  }
  if (e instanceof HttpError && e.status === 429) {
    return 'Too many attempts. Wait a minute, then make a new code on the PC.';
  }
  if (e instanceof HttpError && e.status !== 0) return e.message;
  return "Can't reach your PC. Check that Tailscale is connected on this device and JARVIS is open on the PC.";
}

/** In a browser this page comes from the PC itself: its address is known, only the code is needed. */
export function PairForm({ onPaired }: { onPaired: () => void; initial?: PairTarget | null }) {
  // After # in the link the code never reaches a server log. It works once.
  const [code, setCode] = useState(() => codeFromHash(window.location.hash));
  const [name, setName] = useState(() => guessDeviceName(navigator.userAgent));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice] = useState<string | null>(() => takePairingNotice());

  useEffect(() => {
    const clear = () => window.history.replaceState(window.history.state, '', window.location.pathname);
    // A newer code opened in the same tab.
    const onHash = () => {
      const c = codeFromHash(window.location.hash);
      if (!c) return;
      setCode(c);
      setError(null);
      clear();
    };
    window.addEventListener('hashchange', onHash);
    // Not at once: the router writes the address again when it starts.
    const t = setTimeout(clear, 500);
    return () => {
      clearTimeout(t);
      window.removeEventListener('hashchange', onHash);
    };
  }, []);

  const submit = async () => {
    if (code.length !== PAIR_CODE_LEN) {
      setError(`The pairing code has ${PAIR_CODE_LEN} characters.`);
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const baseUrl = window.location.origin;
      const deviceName = name.trim().slice(0, 40) || 'Browser';
      const r = await pair(baseUrl, code, deviceName);
      const cred = {
        baseUrl,
        deviceId: r.device_id,
        secret: r.device_secret,
        agentName: r.agent_name,
        deviceName,
      };
      await saveCredential(cred);
      startSession(cred);
      setPairingStatus('paired');
      onPaired();
    } catch (e) {
      setError(explain(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: space.xl }}>
      <PairIntro title="Pair this browser">You reached your PC. Enter the code from the JARVIS window to control it.</PairIntro>
      {notice ? <Notice>{notice}</Notice> : null}
      <View style={{ gap: space.lg }}>
        <Field label="Pairing code">
          <Input
            value={code}
            onChangeText={(t) => setCode(cleanPairCode(t).slice(0, PAIR_CODE_LEN))}
            placeholder="8 characters"
            accessibilityLabel="Pairing code"
            autoCapitalize="characters"
            autoCorrect={false}
            onSubmitEditing={() => void submit()}
          />
        </Field>
        <Field label="Name of this device" hint="Shown in the JARVIS window, where you can remove it">
          <Input
            value={name}
            onChangeText={setName}
            maxLength={40}
            accessibilityLabel="Name of this device"
            onSubmitEditing={() => void submit()}
          />
        </Field>
        <ErrorText>{error}</ErrorText>
        <Button title="Pair" busy={busy} onPress={() => void submit()} />
      </View>
      <Text style={type.small}>
        Only pair a device that is yours. Anyone using this browser can control the PC until you
        remove the device in the JARVIS window.
      </Text>
    </View>
  );
}
