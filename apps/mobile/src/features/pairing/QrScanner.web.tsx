import { createElement, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { t } from '../../i18n/language';
import { Button, ErrorText } from '../../ui/components';
import { colors, radius, space, type } from '../../ui/theme';
import { parsePairLink, type PairTarget } from './pairLink';
import { ourReader, type Found, type Reader } from './qrReader';

type NativeReader = { new (o: { formats: string[] }): Reader; getSupportedFormats(): Promise<string[]> };

/** The browser's own reader; iPhones and others have none. */
async function browserReader(): Promise<Reader | null> {
  const own = (window as { BarcodeDetector?: NativeReader }).BarcodeDetector;
  const reads = own && (await own.getSupportedFormats().catch((): string[] => [])).includes('qr_code');
  return own && reads ? new own({ formats: ['qr_code'] }) : null;
}

function problem(e: unknown): string {
  const name = e instanceof Error ? e.name : '';
  if (name === 'NotAllowedError') return t('The camera is not allowed. Allow it for this page in the browser settings, then try again.');
  if (name === 'NotFoundError') return t('This device has no camera.');
  return t('The camera could not be started.');
}

/**
 * The camera of the browser. An app on an iPhone's Home Screen needs it: the Camera app
 * opens links in Safari, which is another app with another memory.
 */
export function QrScanner({
  onFound,
  onCancel,
}: {
  onFound: (t: PairTarget | 'old') => void;
  onCancel: () => void;
}) {
  const video = useRef<HTMLVideoElement | null>(null);
  const found = useRef(onFound);
  found.current = onFound;
  const [error, setError] = useState<string | null>(null);
  const [on, setOn] = useState(false);

  useEffect(() => {
    let over = false;
    let stream: MediaStream | null = null;
    const look = async () => {
      if (!navigator.mediaDevices) throw new Error('no camera here');
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false });
      const el = video.current;
      if (over || !el) return;
      el.srcObject = stream;
      await el.play();
      let theirs = await browserReader();
      let ours = theirs ? null : await ourReader();
      const read = async (): Promise<Found> => {
        if (theirs) {
          try {
            return await theirs.detect(el);
          } catch {
            theirs = null; // an Android without Google's services promises it, but cannot
          }
        }
        ours ??= await ourReader();
        return ours.detect(el).catch((): Found => []); // one bad picture; the next comes soon
      };
      setOn(true);
      while (!over) {
        const codes = el.readyState >= 2 ? await read() : [];
        for (const { rawValue } of codes) {
          const target = parsePairLink(rawValue);
          if (target && !over) {
            over = true;
            found.current(target);
          }
        }
        await new Promise((r) => setTimeout(r, 200));
      }
    };
    const off = () => stream?.getTracks().forEach((track) => track.stop());
    look()
      .catch((e: unknown) => (over ? undefined : setError(problem(e))))
      .finally(off);
    return () => {
      over = true;
      off();
    };
  }, []);

  return (
    <View style={{ gap: space.lg }}>
      {error ? null : (
        <View
          style={{
            aspectRatio: 1,
            borderRadius: radius.lg,
            borderWidth: 1,
            borderColor: colors.border,
            overflow: 'hidden',
            justifyContent: 'center',
          }}
        >
          {createElement('video', {
            ref: video,
            muted: true,
            playsInline: true, // an iPhone would open it full screen
            style: { position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' },
          })}
          {on ? null : <ActivityIndicator color={colors.muted} />}
        </View>
      )}
      <ErrorText>{error}</ErrorText>
      {error ? null : (
        <Text style={[type.secondary, { textAlign: 'center' }]}>
          {t('Point the camera at the QR code in the JARVIS window on your PC')}
        </Text>
      )}
      <Button title={t('Cancel')} variant="secondary" onPress={onCancel} />
    </View>
  );
}
