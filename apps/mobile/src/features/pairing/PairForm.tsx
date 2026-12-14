import { useState } from 'react';
import { Text, View } from 'react-native';

import { saveCredential } from '../../services/credentials';
import { HttpError, pair } from '../../services/http';
import { startSession } from '../../services/session';
import { normalizeBaseUrl } from '../../services/url';
import { Button, Card, ErrorText, Input, Label, Muted, styles } from '../../ui/components';
import { setPairingStatus } from './pairingState';

export const PAIR_CODE_LEN = 8;

/** Codes are 8 chars; accept spaces/dashes and lower case when typing. */
export function cleanPairCode(raw: string): string {
  return raw.replace(/[\s-]/g, '').toUpperCase();
}

export function PairForm({ onPaired }: { onPaired: () => void }) {
  const [url, setUrl] = useState('');
  const [code, setCode] = useState('');
  const [name, setName] = useState('My phone');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setError(null);
    let baseUrl: string;
    try {
      baseUrl = normalizeBaseUrl(url, __DEV__);
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    const c = cleanPairCode(code);
    if (c.length !== PAIR_CODE_LEN) {
      setError(`The pairing code has ${PAIR_CODE_LEN} characters.`);
      return;
    }
    const deviceName = name.trim().slice(0, 64) || 'Phone';
    setBusy(true);
    try {
      const r = await pair(baseUrl, c, deviceName);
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
      if (e instanceof HttpError && (e.status === 401 || e.code === 'PAIRING_FAILED')) {
        setError('Wrong or expired code. Create a new one on the PC (it lasts 2 minutes).');
      } else if (e instanceof HttpError && e.status === 429) {
        setError('Too many attempts. Wait a bit and create a new code.');
      } else {
        setError((e as Error).message);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: 12 }}>
      <Card>
        <Muted>
          Tailscale: install it on the PC and this phone, sign in to the same account, and run
          `tailscale serve` on the PC so it gets a private https:// address only your devices can
          reach.
        </Muted>
      </Card>
      <Label>PC address</Label>
      <Input
        value={url}
        onChangeText={setUrl}
        placeholder="https://my-pc.tailnet-name.ts.net"
        autoCapitalize="none"
        autoCorrect={false}
        keyboardType="url"
      />
      <Label>Pairing code</Label>
      <Input
        value={code}
        onChangeText={(t) => setCode(cleanPairCode(t).slice(0, PAIR_CODE_LEN))}
        placeholder="8 characters, shown on the PC"
        autoCapitalize="characters"
        autoCorrect={false}
      />
      <Label>This phone's name</Label>
      <Input value={name} onChangeText={setName} maxLength={64} />
      <ErrorText>{error}</ErrorText>
      <Button title="Pair" busy={busy} onPress={() => void submit()} />
      <Text style={styles.muted}>
        Get the code on the PC by starting pairing in JARVIS (POST /v1/pairing/start). It is valid
        for 2 minutes. The phone keeps its key in the Android Keystore; the Gemini key stays on
        the PC.
      </Text>
    </View>
  );
}
