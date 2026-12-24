import { useEffect, useState } from 'react';
import { Image, Linking, Text, View } from 'react-native';

import { saveCredential } from '../../services/credentials';
import { HttpError, checkReachable, pair } from '../../services/http';
import { startSession } from '../../services/session';
import { normalizeBaseUrl } from '../../services/url';
import { Button, Card, ErrorText, Input, Label, Muted, styles } from '../../ui/components';
import { colors } from '../../ui/theme';
import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';
import { PairTarget } from './pairLink';
import { setPairingStatus, takePairingNotice } from './pairingState';
import { QrScanner } from './QrScanner';

export { PAIR_CODE_LEN, cleanPairCode };

const TAILSCALE_PLAY = 'market://details?id=com.tailscale.ipn';
const TAILSCALE_WEB = 'https://play.google.com/store/apps/details?id=com.tailscale.ipn';

/** Play Store page: shows Install, or Open when Tailscale is already installed. */
function openTailscale() {
  void Linking.openURL(TAILSCALE_PLAY).catch(() => Linking.openURL(TAILSCALE_WEB));
}

type Reach = 'checking' | 'ok' | 'unreachable';

export function friendlyPairError(e: unknown): { text: string; tailscaleHint: boolean } {
  if (e instanceof HttpError && e.status !== 0) {
    if (e.status === 401 || e.code === 'PAIRING_FAILED') {
      return { text: 'The code was wrong or expired. Press "New code" on the PC and scan again.', tailscaleHint: false };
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
  const [step, setStep] = useState<1 | 2>(1);
  const [notice] = useState<string | null>(() => takePairingNotice());
  const [reach, setReach] = useState<Reach>('checking');

  const probe = (baseUrl: string) => {
    setReach('checking');
    void checkReachable(baseUrl).then((ok) => setReach(ok ? 'ok' : 'unreachable'));
  };
  useEffect(() => {
    if (target) probe(target.baseUrl);
  }, [target]);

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
    <Button title="Open Tailscale" variant="secondary" onPress={openTailscale} />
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
          <Text style={[styles.text, { marginTop: 8 }]}>
            {reach === 'checking'
              ? 'Checking the connection…'
              : reach === 'ok'
                ? 'PC found'
                : "Can't reach the PC yet"}
          </Text>
          {reach === 'unreachable' ? (
            <Muted>
              Open Tailscale on this phone, sign in with the same account as the PC, and turn it
              on until it says Connected. Then press Check again.
            </Muted>
          ) : null}
        </Card>
        {reach === 'unreachable' ? (
          <View style={{ gap: 12 }}>
            <Button title="Open Tailscale" variant="secondary" onPress={openTailscale} />
            <Button title="Check again" variant="secondary" onPress={() => probe(target.baseUrl)} />
          </View>
        ) : null}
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
      <View style={{ alignItems: 'center', gap: 8, paddingVertical: 8 }}>
        <Image
          source={require('../../../assets/icon.png')}
          style={{ width: 72, height: 72, borderRadius: 18 }}
          accessibilityIgnoresInvertColors
        />
        <Text style={[styles.text, { fontSize: 22, fontWeight: '700' }]}>Welcome to JARVIS</Text>
        <Muted>Control your PC by voice, from anywhere. Two steps.</Muted>
      </View>
      {notice ? (
        <Card style={{ borderColor: colors.amber }}>
          <Text style={styles.text}>{notice}</Text>
        </Card>
      ) : null}
      <Card>
        <Text style={[styles.text, { fontWeight: '700' }]}>
          {step === 1 ? 'Step 1 of 2: ' : 'Step 1 done: '}Tailscale on this phone
        </Text>
        <Muted>
          Tailscale is the private, encrypted link between this phone and your PC, so it works on
          any Wi-Fi or mobile data. Install it, open it, sign in with the same account you used on
          the PC, and turn it on until it says Connected.
        </Muted>
        {step === 1 ? (
          <View style={{ gap: 12, marginTop: 12 }}>
            <Button title="Install or open Tailscale" onPress={openTailscale} />
            <Button title="Done, it says Connected" variant="success" onPress={() => setStep(2)} />
          </View>
        ) : null}
      </Card>
      <Card style={step === 1 ? { opacity: 0.5 } : undefined}>
        <Text style={[styles.text, { fontWeight: '700' }]}>Step 2 of 2: Scan the QR code</Text>
        <Muted>On the PC, open JARVIS. It shows a QR code in step 3 (or press "Add another device"). Scan it here.</Muted>
        {step === 2 ? (
          <View style={{ marginTop: 12 }}>
            <Button title="Scan QR code" onPress={() => { setError(null); setScanning(true); }} />
          </View>
        ) : null}
      </Card>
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
