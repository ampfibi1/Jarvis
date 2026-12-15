import {
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  type RecordingOptions,
} from 'expo-audio';
import * as Speech from 'expo-speech';
import { useCallback, useEffect, useRef, useState } from 'react';

import { TERMINAL_TASK_STATES, type Language } from '../../protocol/types';
import { authHeader } from '../../services/credentials';
import { transcribe } from '../../services/http';
import {
  answerTask,
  currentCredential,
  describeError,
  emergencyStop,
  submitTask,
} from '../../services/session';
import { deleteFile, fileSize, nativeUploader } from '../../services/upload';
import { store, useAppState } from '../../state/store';
import { approvalPrompt, speechLanguage, spokenReply } from './reply';
import { isStopCommand } from './stopWords';
import { VOICE_RECORDING } from './useVoiceRecorder';
import { SilenceDetector, isAlreadyPrepared } from './vad';

/**
 * Hands-free conversation: tap once, then just talk.
 *
 * listening → (speech, then a pause) → thinking (transcribe on the PC, start
 * the task) → working (JARVIS drives the PC; steps are not read out) →
 * speaking (the result, or a question) → listening again. Approvals are still
 * tapped on the phone: JARVIS says what it wants to do and waits.
 * Tap again, or stay quiet for 15 s, to end the conversation.
 */
export type TalkPhase =
  | 'off'
  | 'listening'
  | 'hearing'
  | 'thinking'
  | 'working'
  | 'approval'
  | 'speaking';

const RECORDING: RecordingOptions = { ...VOICE_RECORDING, isMeteringEnabled: true };
const POLL_MS = 150;

export function useConversation() {
  const recorder = useAudioRecorder(RECORDING);
  const [phase, setPhaseState] = useState<TalkPhase>('off');
  const [heard, setHeard] = useState<string | null>(null);
  const [reply, setReply] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const phaseRef = useRef<TalkPhase>('off');
  const activeRef = useRef(false); // conversation on
  const taskRef = useRef<string | null>(null);
  const langRef = useRef<Language | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const spokenFor = useRef<Set<string>>(new Set());
  const recordingRef = useRef(false);

  const setPhase = (p: TalkPhase) => {
    phaseRef.current = p;
    setPhaseState(p);
  };

  const clearPoll = () => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = null;
  };

  const stopRecorder = useCallback(async () => {
    clearPoll();
    if (!recordingRef.current) return;
    recordingRef.current = false;
    try {
      await recorder.stop();
    } catch {
      /* already stopped */
    }
  }, [recorder]);

  /** prepare → record, recovering from a session left prepared (Android). */
  const startRecorder = useCallback(async () => {
    await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
    try {
      await recorder.prepareToRecordAsync();
    } catch (e) {
      if (!isAlreadyPrepared(e)) throw e;
      try {
        await recorder.stop();
      } catch {
        /* nothing to stop */
      }
      await recorder.prepareToRecordAsync();
    }
    recorder.record();
    recordingRef.current = true;
  }, [recorder]);

  const say = useCallback((text: string, then: () => void) => {
    setReply(text);
    if (!text) {
      then();
      return;
    }
    setPhase('speaking');
    void setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }).finally(() =>
      Speech.speak(text, {
        language: speechLanguage(langRef.current),
        rate: 1.05,
        onDone: then,
        onStopped: () => undefined,
        onError: then,
      }),
    );
  }, []);

  // listen ↔ handleUtterance call each other; refs keep them in sync.
  const listenRef = useRef<() => Promise<void>>(async () => undefined);

  const handleUtterance = useCallback(async () => {
    const uri = recorder.uri;
    await stopRecorder();
    setPhase('thinking');
    const cred = currentCredential();
    try {
      if (!uri) throw new Error('Nothing was recorded.');
      if (!cred) throw new Error('Not paired with a PC.');
      const size = await fileSize(recorder.uri ?? uri);
      const r = await transcribe(
        { baseUrl: cred.baseUrl, authorization: authHeader(cred) },
        recorder.uri ?? uri,
        size,
        nativeUploader,
      );
      const text = r.text.trim();
      if (!activeRef.current) return;
      if (!text) {
        void listenRef.current();
        return;
      }
      setHeard(text);
      langRef.current = r.language;
      if (isStopCommand(text)) {
        await emergencyStop();
        say('Stopped.', () => void listenRef.current());
        return;
      }
      const pending = taskRef.current ? store.getState().tasks[taskRef.current] : undefined;
      if (pending && pending.state === 'needs_user_input') {
        await answerTask(pending.task_id, text);
      } else {
        const ev = await submitTask(text, 'voice', r.language);
        if (ev.type === 'task_created') taskRef.current = ev.payload.task.task_id;
      }
      setPhase('working');
    } catch (e) {
      const msg = describeError(e);
      setError(msg);
      if (activeRef.current) say(msg, () => void listenRef.current());
    } finally {
      if (uri) void deleteFile(uri);
    }
  }, [recorder, say, stopRecorder]);

  const listen = useCallback(async () => {
    if (!activeRef.current) return;
    setError(null);
    try {
      await startRecorder();
    } catch (e) {
      setError(describeError(e));
      activeRef.current = false;
      setPhase('off');
      return;
    }
    setPhase('listening');
    const vad = new SilenceDetector();
    clearPoll();
    pollRef.current = setInterval(() => {
      const st = vad.feed(recorder.getStatus().metering, Date.now());
      if (st === 'speaking' && phaseRef.current === 'listening') setPhase('hearing');
      if (st === 'done') {
        clearPoll();
        void handleUtterance();
      } else if (st === 'no_speech') {
        void stopRecorder().then(() => {
          activeRef.current = false;
          setPhase('off');
        });
      }
    }, POLL_MS);
  }, [recorder, startRecorder, stopRecorder, handleUtterance]);
  listenRef.current = listen;

  const start = useCallback(async () => {
    if (activeRef.current) return;
    const perm = await requestRecordingPermissionsAsync();
    if (!perm.granted) {
      setError('Microphone permission is needed to talk to JARVIS.');
      return;
    }
    activeRef.current = true;
    void Speech.stop();
    await listen();
  }, [listen]);

  const end = useCallback(async () => {
    activeRef.current = false;
    void Speech.stop();
    await stopRecorder();
    setPhase('off');
  }, [stopRecorder]);

  // Follow the task JARVIS is working on: speak approvals, questions, results.
  const task = useAppState((s) => (taskRef.current ? s.tasks[taskRef.current] : undefined));
  const approvals = useAppState((s) => s.approvals);
  useEffect(() => {
    if (!task || !activeRef.current) return;
    const key = `${task.task_id}:${task.state}:${task.updated_at}`;
    const pendingApproval = Object.values(approvals).find((a) => a.task_id === task.task_id);
    if (pendingApproval) {
      const k = `approval:${pendingApproval.approval_id}`;
      if (!spokenFor.current.has(k)) {
        spokenFor.current.add(k);
        setPhase('approval');
        say(approvalPrompt(pendingApproval), () => setPhase('approval'));
      }
      return;
    }
    if (phaseRef.current === 'approval') setPhase('working');
    const done = (TERMINAL_TASK_STATES as readonly string[]).includes(task.state);
    if ((done || task.state === 'needs_user_input') && !spokenFor.current.has(key)) {
      spokenFor.current.add(key);
      if (done) taskRef.current = null;
      say(spokenReply(task), () => void listenRef.current());
    }
  }, [task, approvals, say]);

  useEffect(
    () => () => {
      activeRef.current = false;
      clearPoll();
      void Speech.stop();
    },
    [],
  );

  return { phase, heard, reply, error, start, end, active: phase !== 'off' };
}
