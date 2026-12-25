import {
  AudioQuality,
  IOSOutputFormat,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  type RecordingOptions,
} from 'expo-audio';
import { useCallback, useEffect, useRef, useState } from 'react';

import { MAX_AUDIO_SECONDS, type Language } from '../../protocol/types';
import { transcribe } from '../../services/http';
import { currentCredential } from '../../services/session';
import { apiOf, uploaderOf } from '../../services/reach';
import { deleteFile, fileSize } from '../../services/upload';
import { isAlreadyPrepared } from './vad';
import { webRecordingType } from './webMime';
import { chosenLanguage, t } from '../../i18n/language';

/** Mono AAC in an MP4 (.m4a) container, 16 kHz, ~32 kbps: ~240 KB per minute. */
export const VOICE_RECORDING: RecordingOptions = {
  extension: '.m4a',
  sampleRate: 16000,
  numberOfChannels: 1,
  bitRate: 32000,
  android: { outputFormat: 'mpeg4', audioEncoder: 'aac' },
  ios: { outputFormat: IOSOutputFormat.MPEG4AAC, audioQuality: AudioQuality.MEDIUM },
  web: { mimeType: webRecordingType(), bitsPerSecond: 32000 },
};

export type VoicePhase = 'idle' | 'recording' | 'transcribing';

export interface VoiceResult {
  text: string;
  language: Language;
}

/**
 * Hold-to-talk: start() on press-in, finish() on release. Recording stops by
 * itself after 60 s and is uploaded to POST /v1/transcribe on the PC.
 */
export function useVoiceRecorder(onResult: (r: VoiceResult) => void) {
  const recorder = useAudioRecorder(VOICE_RECORDING);
  const [phase, setPhase] = useState<VoicePhase>('idle');
  const [error, setError] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const limitTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const phaseRef = useRef<VoicePhase>('idle');
  // Finger lifted while start() was still waiting (permission prompt, audio setup).
  const releasedRef = useRef(false);
  const onResultRef = useRef(onResult);
  onResultRef.current = onResult;

  const setP = (p: VoicePhase) => {
    phaseRef.current = p;
    setPhase(p);
  };

  const finish = useCallback(async () => {
    releasedRef.current = true;
    if (phaseRef.current !== 'recording') return;
    if (limitTimer.current) clearTimeout(limitTimer.current);
    limitTimer.current = null;
    setP('transcribing');
    setStartedAt(null);
    let uri: string | null = null;
    try {
      await recorder.stop();
      uri = recorder.uri;
      const cred = currentCredential();
      if (!uri) throw new Error(t('Nothing was recorded.'));
      if (!cred) throw new Error(t('Not paired with a PC.'));
      const size = await fileSize(uri);
      const r = await transcribe(apiOf(cred), uri, size, uploaderOf(cred), chosenLanguage());
      if (!r.text.trim()) throw new Error(t('No speech was recognised. Try again.'));
      onResultRef.current(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (uri) void deleteFile(uri);
      setP('idle');
    }
  }, [recorder]);

  const start = useCallback(async () => {
    if (phaseRef.current !== 'idle') return;
    releasedRef.current = false;
    setError(null);
    try {
      const perm = await requestRecordingPermissionsAsync();
      if (!perm.granted) {
        setError(t('Microphone permission is needed to talk to JARVIS.'));
        return;
      }
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      try {
        await recorder.prepareToRecordAsync();
      } catch (e) {
        // A previous session was prepared but never recorded or stopped.
        if (!isAlreadyPrepared(e)) throw e;
        await recorder.stop().catch(() => undefined);
        await recorder.prepareToRecordAsync();
      }
      if (releasedRef.current) {
        // A tap, or the first-time permission prompt: don't start a 60 s recording,
        // and release the prepared session so the next prepare works.
        await recorder.stop().catch(() => undefined);
        setError(t('Hold the mic button while you speak.'));
        return;
      }
      recorder.record({ forDuration: MAX_AUDIO_SECONDS });
      setP('recording');
      setStartedAt(Date.now());
      limitTimer.current = setTimeout(() => void finish(), MAX_AUDIO_SECONDS * 1000);
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Could not start recording'));
      setP('idle');
    }
  }, [recorder, finish]);

  useEffect(
    () => () => {
      if (limitTimer.current) clearTimeout(limitTimer.current);
    },
    [],
  );

  return { phase, error, startedAt, start, finish, clearError: () => setError(null) };
}
