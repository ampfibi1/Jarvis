import { useEffect, useState } from 'react';
import { Linking, Text, View } from 'react-native';

import { saveCredential } from '../../services/credentials';
import { HttpError, checkReachable, pair } from '../../services/http';
import { startSession } from '../../services/session';
import { normalizeBaseUrl } from '../../services/url';
import { Button, Card, Dot, ErrorText, Field, Input } from '../../ui/components';
import { space, type } from '../../ui/theme';
import { PAIR_CODE_LEN, cleanPairCode } from './pairCode';
import { Notice, PairIntro, Step } from './PairIntro';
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

  const nameField = (
    <Field label="Name of this phone" hint="Shown in the JARVIS window, where you can remove it">
      <Input value={name} onChangeText={setName} maxLength={40} accessibilityLabel="Name of this phone" />
    </Field>
  );

  if (target) {
    const host = new URL(target.baseUrl).hostname;
    return (
      <View style={{ gap: space.xl }}>
        <PairIntro title="Pair with this PC?">
          Only pair a phone that is yours. It can control the PC until you remove it there.
        </PairIntro>
        <Card>
          <Text style={type.mono} selectable>
            {host}
          </Text>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
            <Dot tone={reach === 'ok' ? 'ok' : reach === 'checking' ? 'neutral' : 'bad'} />
            <Text style={type.secondary}>
              {reach === 'checking' ? 'Checking the connection…' : reach === 'ok' ? 'PC found' : "Can't reach the PC yet"}
            </Text>
          </View>
          {reach === 'unreachable' ? (
            <View style={{ gap: space.md, marginTop: space.xs }}>
              <Text style={type.secondary}>
                Open Tailscale on this phone, sign in with the same account as the PC, and turn it
                on until it says Connected. Then press Check again.
              </Text>
              <Button title="Open Tailscale" variant="secondary" onPress={openTailscale} />
              <Button title="Check again" variant="secondary" onPress={() => probe(target.baseUrl)} />
            </View>
          ) : null}
        </Card>
        {nameField}
        <ErrorText>{error}</ErrorText>
        <View style={{ gap: space.md }}>
          <Button title="Pair" busy={busy} onPress={() => void doPair(target.baseUrl, target.code)} />
          {hint}
          <Button title="Scan again" variant="ghost" onPress={() => { setTarget(null); setScanning(true); }} />
        </View>
      </View>
    );
  }

  return (
    <View style={{ gap: space.xl }}>
      <PairIntro title="Connect to your PC">Control your PC by voice, from anywhere. It takes two steps.</PairIntro>
      {notice ? <Notice>{notice}</Notice> : null}
      <View style={{ gap: space.lg }}>
        <Step n={1} title="Tailscale on this phone" state={step === 1 ? 'now' : 'done'}>
          <Text style={type.secondary}>
            Tailscale is the private, encrypted link between this phone and your PC, so it works on
            any Wi-Fi or mobile data. Install it, open it, sign in with the same account you used on
            the PC, and turn it on until it says Connected.
          </Text>
          <View style={{ gap: space.sm, marginTop: space.sm }}>
            <Button title="Install or open Tailscale" onPress={openTailscale} />
            <Button title="Done, it says Connected" variant="secondary" onPress={() => setStep(2)} />
          </View>
        </Step>
        <Step n={2} title="Scan the QR code" state={step === 2 ? 'now' : 'later'}>
          <Text style={type.secondary}>
            On the PC, open JARVIS. It shows a QR code in step 3 (or press "Add another device"). Scan it here.
          </Text>
          <View style={{ marginTop: space.sm }}>
            <Button title="Scan QR code" onPress={() => { setError(null); setScanning(true); }} />
          </View>
        </Step>
      </View>
      {hint}
      <ErrorText>{error}</ErrorText>
      {manual ? (
        <View style={{ gap: space.lg }}>
          <Field label="PC address">
            <Input
              value={url}
              onChangeText={setUrl}
              placeholder="https://my-pc.tailnet-name.ts.net"
              accessibilityLabel="PC address"
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="url"
            />
          </Field>
          <Field label="Pairing code">
            <Input
              value={code}
              onChangeText={(t) => setCode(cleanPairCode(t).slice(0, PAIR_CODE_LEN))}
              placeholder="8 characters, shown on the PC"
              accessibilityLabel="Pairing code"
              autoCapitalize="characters"
              autoCorrect={false}
            />
          </Field>
          {nameField}
          <Button title="Pair" busy={busy} onPress={submitManual} />
        </View>
      ) : (
        <Button title="Type the code instead" variant="ghost" onPress={() => setManual(true)} />
      )}
    </View>
  );
}
