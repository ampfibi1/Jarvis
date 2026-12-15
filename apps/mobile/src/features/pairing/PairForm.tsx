import { useState } from 'react';
import { Linking, Text, View } from 'react-native';

import { saveCredential } from '../../services/credentials';
import { HttpError, pair } from '../../services/http';
import { startSession } from '../../services/session';
import { normalizeBaseUrl } from '../../services/url';
import { Button, Card, ErrorText, Input, Label, Muted, styles } from '../../ui/components';
import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';
import { PairTarget } from './pairLink';
import { setPairingStatus } from './pairingState';
import { QrScanner } from './QrScanner';

export { PAIR_CODE_LEN, cleanPairCode };

const TAILSCALE_PLAY = 'market://details?id=com.tailscale.ipn';
const TAILSCALE_WEB = 'https://play.google.com/store/apps/details?id=com.tailscale.ipn';

export function friendlyPairError(e: unknown): { text: string; tailscaleHint: boolean } {
  if (e instanceof HttpError) {
    if (e.status === 401 || e.code === 'PAIRING_FAILED') {
      return { text: 'The code was wrong or expired. Press "Pair a phone" on the PC again.', tailscaleHint: false };
    }
    if (e.status === 429) {
      return { text: 'Too many attempts. Wait a minute, then make a new code on the PC.', tailscaleHint: false };
    }
    return { text: e.message, tailscaleHint: false };
  }
  // No HTTP answer at all: almost always Tailscale off on this phone or the PC.
  return {
    text:
      "Can't reach your PC. Open the Tailscale app on this phone, sign in with the same account " +
      'as the PC, and make sure it says Connected. Also check that JARVIS is open on the PC.',
    tailscaleHint: true,
  };
}

/**
 * Pairing: scan the QR code in the PC's JARVIS window (or type the address and
 * code), confirm the PC name, done.
 */
export function PairForm({ onPaired, initial }: { onPaired: () => void; initial?: PairTarget | null }) {
  const [scanning, setScanning] = useState(false);
  const [target, setTarget] = useState<PairTarget | null>(initial ?? null);
  const [manual, setManual] = useState(false);
  const [url, setUrl] = useState('');
  const [code, setCode] = useState('');
  const [name, setName] = useState('My phone');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tailscaleHint, setTailscaleHint] = useState(false);

  const doPair = async (baseUrl: string, c: string) => {
    setError(null);
    setTailscaleHint(false);
    const deviceName = name.trim().slice(0, 40) || 'Phone';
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
      const f = friendlyPairError(e);
      setError(f.text);
      setTailscaleHint(f.tailscaleHint);
    } finally {
      setBusy(false);
    }
  };

  const submitManual = () => {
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
    void doPair(baseUrl, c);
  };

  const hint = tailscaleHint ? (
    <Button
      title="Get Tailscale"
      variant="secondary"
      onPress={() => void Linking.openURL(TAILSCALE_PLAY).catch(() => Linking.openURL(TAILSCALE_WEB))}
    />
  ) : null;

  if (scanning) {
    return (
      <QrScanner
        onFound={(t) => {
          setScanning(false);
          setTarget(t);
        }}
        onCancel={() => setScanning(false)}
      />
    );
  }

  if (target) {
    const host = new URL(target.baseUrl).hostname;
    return (
      <View style={{ gap: 12 }}>
        <Card>
          <Text style={[styles.text, { fontWeight: "700", fontSize: 18 }]}>Pair with this PC?</Text>
          <Muted selectable>{host}</Muted>
        </Card>
        <Label>This phone's name</Label>
        <Input value={name} onChangeText={setName} maxLength={40} />
        <ErrorText>{error}</ErrorText>
        <Button title="Pair" busy={busy} onPress={() => void doPair(target.baseUrl, target.code)} />
        {hint}
        <Button title="Scan again" variant="secondary" onPress={() => { setTarget(null); setScanning(true); }} />
      </View>
    );
  }

  return (
    <View style={{ gap: 12 }}>
      <Card>
        <Muted>
          1. On this phone, install Tailscale and sign in with the same account as the PC.{'\n'}
          2. On the PC, open JARVIS and press "Pair a phone".{'\n'}
          3. Scan the QR code it shows.
        </Muted>
      </Card>
      <Button title="Scan QR code" onPress={() => { setError(null); setScanning(true); }} />
      {hint}
      <ErrorText>{error}</ErrorText>
      {manual ? (
        <View style={{ gap: 12 }}>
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
          <Input value={name} onChangeText={setName} maxLength={40} />
          <Button title="Pair" busy={busy} onPress={submitManual} />
        </View>
      ) : (
        <Button title="Type the code instead" variant="secondary" onPress={() => setManual(true)} />
      )}
    </View>
  );
}
