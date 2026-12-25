import {
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  type RecordingOptions,
} from 'expo-audio';
import * as Speech from 'expo-speech';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Animated, Platform } from 'react-native';

import { TERMINAL_TASK_STATES, type Language, type VoiceState } from '../../protocol/types';
import { transcribe } from '../../services/http';
import {
  answerTask,
  currentCredential,
  describeError,
  emergencyStop,
  showVoice,
  submitTask,
} from '../../services/session';
import { apiOf, uploaderOf } from '../../services/reach';
import { deleteFile, fileSize } from '../../services/upload';
import { store, useAppState } from '../../state/store';
import { NATIVE } from '../../ui/Water';
import { loudness } from '../../ui/wave';
import { spokenFor as phrasesFor, speechVoice } from '../../i18n/spoken';
import { approvalPrompt, spokenReply } from './reply';
import { isStopCommand } from './stopWords';
import { VOICE_RECORDING } from './useVoiceRecorder';
import { SilenceDetector, isAlreadyPrepared } from './vad';
import { chosenLanguage, t } from '../../i18n/language';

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

/**
 * Not every device tells when it has spoken: one without voices, the browser inside
 * another app, or Chrome after a long text. Without these limits JARVIS would wait for
 * ever. The second one is slower than any voice.
 */
const SPEECH_BEGINS_MS = 5_000;
const speechEndsMs = (text: string) => 5_000 + text.length * 250;
const quiet = () => void Speech.stop().catch(() => undefined);

export function useConversation() {
  const recorder = useAudioRecorder(RECORDING);
  const [phase, setPhaseState] = useState<TalkPhase>('off');
  const [heard, setHeard] = useState<string | null>(null);
  const [reply, setReply] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // 0..1, how loud you are right now; moves the water, never re-renders.
  const level = useRef(new Animated.Value(0)).current;
  const showLevel = useCallback(
    (to: number) =>
      Animated.timing(level, { toValue: to, duration: POLL_MS, useNativeDriver: NATIVE }).start(),
    [level],
  );

  const phaseRef = useRef<TalkPhase>('off');
  const activeRef = useRef(false); // conversation on
  const taskRef = useRef<string | null>(null);
  const langRef = useRef<Language | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const spokenFor = useRef<Set<string>>(new Set());
  const recordingRef = useRef(false);
  // Bumped when a conversation starts or ends: work begun earlier (an upload, a
  // starting microphone, speech) checks it so it can't act after the user ended.
  const genRef = useRef(0);
  const utteranceRef = useRef(0);
  const startingRef = useRef<Promise<void> | null>(null);
  const endingRef = useRef<Promise<void> | null>(null);

  const setPhase = (p: TalkPhase) => {
    phaseRef.current = p;
    setPhaseState(p);
  };

  const clearPoll = () => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = null;
    showLevel(0);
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
    const gen = genRef.current;
    const utterance = ++utteranceRef.current;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let over = false;
    const next = () => {
      clearTimeout(timer);
      if (over || gen !== genRef.current || utterance !== utteranceRef.current) return;
      over = true;
      then();
    };
    const waitFor = (ms: number) => {
      clearTimeout(timer);
      if (over) return;
      timer = setTimeout(() => {
        if (gen === genRef.current && utterance === utteranceRef.current) quiet();
        next();
      }, ms);
    };
    if (!text) {
      next();
      return;
    }
    setPhase('speaking');
    quiet(); // a newer message replaces one still being read out
    void setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true })
      .catch(() => undefined)
      .then(() => {
        if (gen !== genRef.current || utterance !== utteranceRef.current) return;
        waitFor(SPEECH_BEGINS_MS);
        Speech.speak(text.slice(0, Speech.maxSpeechInputLength), {
          language: speechVoice(text, langRef.current),
          rate: 1.05,
          onStart: () => waitFor(speechEndsMs(text)),
          onDone: next,
          onStopped: () => undefined,
          onError: next,
        });
      });
  }, []);

  // listen ↔ handleUtterance call each other; refs keep them in sync.
  const listenRef = useRef<() => Promise<void>>(async () => undefined);
  const endRef = useRef<() => Promise<void>>(async () => undefined);

  const handleUtterance = useCallback(async () => {
    const gen = genRef.current;
    const live = () => gen === genRef.current && activeRef.current;
    await stopRecorder();
    const uri = recorder.uri;
    if (!live()) {
      if (uri) void deleteFile(uri);
      return;
    }
    setPhase('thinking');
    setError(null);
    const cred = currentCredential();
    try {
      if (!uri) throw new Error(t('Nothing was recorded.'));
      if (!cred) throw new Error(t('Not paired with a PC.'));
      const size = await fileSize(uri);
      const r = await transcribe(apiOf(cred), uri, size, uploaderOf(cred), chosenLanguage());
      const language = chosenLanguage() ?? r.language;
      const text = r.text.trim();
      if (!live()) return;
      if (!text) {
        void listenRef.current();
        return;
      }
      setHeard(text);
      setReply(null); // it belongs to the request before
      langRef.current = language;
      if (isStopCommand(text)) {
        await emergencyStop();
        // Nothing runs until Resume is pressed, so don't keep listening.
        if (live()) say(phrasesFor(language).stopped, () => void endRef.current());
        return;
      }
      const pending = taskRef.current ? store.getState().tasks[taskRef.current] : undefined;
      if (pending && pending.state === 'needs_user_input') {
        await answerTask(pending.task_id, text);
      } else {
        const ev = await submitTask(text, 'voice', language);
        if (ev.type === 'task_created') taskRef.current = ev.payload.task.task_id;
      }
      if (live()) setPhase('working');
    } catch (e) {
      if (!live()) return;
      const msg = describeError(e);
      setError(msg);
      say(msg, () => void listenRef.current());
    } finally {
      if (uri) void deleteFile(uri);
    }
  }, [recorder, say, stopRecorder]);

  const listen = useCallback(async () => {
    if (!activeRef.current) return;
    const gen = genRef.current;
    try {
      const starting = startRecorder();
      startingRef.current = starting;
      await starting;
    } catch (e) {
      if (gen !== genRef.current) return;
      setError(describeError(e));
      activeRef.current = false;
      setPhase('off');
      return;
    }
    // Ended while the microphone was starting: end() is waiting to stop it.
    if (gen !== genRef.current) return;
    setPhase('listening');
    const vad = new SilenceDetector();
    clearPoll();
    pollRef.current = setInterval(() => {
      const { metering } = recorder.getStatus();
      showLevel(loudness(metering));
      const st = vad.feed(metering, Date.now());
      if (st === 'speaking' && phaseRef.current === 'listening') setPhase('hearing');
      if (st === 'done') {
        clearPoll();
        void handleUtterance();
      } else if (st === 'no_speech') {
        void endRef.current();
      }
    }, POLL_MS);
  }, [recorder, startRecorder, stopRecorder, handleUtterance]);
  listenRef.current = listen;

  const start = useCallback(async () => {
    if (activeRef.current) return;
    activeRef.current = true;
    const gen = ++genRef.current;
    langRef.current = chosenLanguage();
    // Safari only lets a page talk later if it first spoke during a tap.
    if (Platform.OS === 'web') Speech.speak(' ', { volume: 0 });
    setError(null);
    await endingRef.current?.catch(() => undefined);
    let granted = false;
    try {
      granted = (await requestRecordingPermissionsAsync()).granted;
    } catch {
      /* treated as not granted */
    }
    if (gen !== genRef.current) return;
    if (!granted) {
      activeRef.current = false;
      setError(t('Microphone permission is needed to talk to JARVIS.'));
      return;
    }
    quiet();
    await listen();
  }, [listen]);

  const end = useCallback(async () => {
    activeRef.current = false;
    genRef.current += 1;
    setPhase('off');
    quiet();
    const ending = (async () => {
      // A microphone that is still starting can only be stopped once it runs.
      await startingRef.current?.catch(() => undefined);
      const unused = recordingRef.current;
      await stopRecorder();
      // Every recording is a new file. This one goes nowhere, so it must not stay here.
      const uri = unused ? recorder.uri : null;
      if (uri) void deleteFile(uri);
    })();
    endingRef.current = ending;
    await ending;
  }, [recorder, stopRecorder]);
  endRef.current = end;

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
        const id = pendingApproval.approval_id;
        // It may have been answered while JARVIS was still talking.
        say(approvalPrompt(pendingApproval, langRef.current), () =>
          setPhase(store.getState().approvals[id] ? 'approval' : 'working'),
        );
      }
      return;
    }
    if (phaseRef.current === 'approval') setPhase('working');
    const done = (TERMINAL_TASK_STATES as readonly string[]).includes(task.state);
    if ((done || task.state === 'needs_user_input') && !spokenFor.current.has(key)) {
      spokenFor.current.add(key);
      if (done) taskRef.current = null;
      say(spokenReply(task, langRef.current), () => void listenRef.current());
    }
  }, [task, approvals, say]);

  // What was said belongs to the spoken task. It goes away when another one starts
  // (typed, a routine, from the PC), and the answer when the task went on without it.
  const currentId = useAppState((s) => s.currentTaskId);
  const currentState = useAppState((s) => (s.currentTaskId ? s.tasks[s.currentTaskId]?.state : undefined));
  const shownId = useRef(currentId);
  useEffect(() => {
    const now = currentId ? store.getState().tasks[currentId] : undefined;
    const mine = activeRef.current && now?.source === 'voice';
    if (currentId !== shownId.current && !mine) setHeard(null);
    if (!mine) setReply(null);
    shownId.current = currentId;
  }, [currentId, currentState]);

  useEffect(
    () => () => {
      activeRef.current = false;
      genRef.current += 1;
      clearPoll();
      quiet();
    },
    [],
  );

  // The bar on the PC listens along.
  const voice =
    phase === 'listening' || phase === 'hearing'
      ? 'listening'
      : phase === 'thinking'
        ? 'thinking'
        : 'off';
  const shown = useRef<VoiceState>('off');
  useEffect(() => {
    if (shown.current === voice) return;
    shown.current = voice;
    showVoice(voice);
  }, [voice]);
  useEffect(
    () => () => {
      if (shown.current !== 'off') showVoice('off');
    },
    [],
  );

  return { phase, heard, reply, error, level, start, end, active: phase !== 'off' };
}
