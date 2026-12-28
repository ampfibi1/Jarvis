import {
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  type RecordingOptions,
} from 'expo-audio';
import * as Speech from 'expo-speech';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Animated, Platform } from 'react-native';

import { TERMINAL_TASK_STATES, type Language, type Task, type VoiceState } from '../../protocol/types';
import { AgentRequestError } from '../../services/agentClient';
import { transcribe } from '../../services/http';
import {
  answerTask,
  currentCredential,
  describeError,
  emergencyStop,
  sayToTask,
  showVoice,
  submitTask,
  taskCommand,
} from '../../services/session';
import { apiOf, uploaderOf } from '../../services/reach';
import { deleteFile, fileSize } from '../../services/upload';
import { store, useAppState } from '../../state/store';
import { NATIVE } from '../../ui/Water';
import { loudness } from '../../ui/wave';
import { spokenFor as phrasesFor, speechVoice } from '../../i18n/spoken';
import { askPhoneAi, isWork, phoneService, type Turn } from '../ai/phoneAi';
import { BEEPS, earsThere, mayListen } from './ears';
import { isEcho } from './echo';
import { listenLive, type Live } from './live';
import { phoneLanguage } from './platform';
import { approvalPrompt, spokenReply } from './reply';
import { isSimple } from './simple';
import { createSpeaker, quiet, sentences, type Speaker } from './speaker';
import { isStopCommand, normalizeUtterance } from './stopWords';
import { talkSettings } from './talkSettings';
import { VOICE_RECORDING } from './useVoiceRecorder';
import { NO_SPEECH_TIMEOUT_MS, SilenceDetector, isAlreadyPrepared } from './vad';
import { isYes } from './yes';
import { chosenLanguage, t } from '../../i18n/language';

/**
 * Hands-free conversation: tap once, then just talk.
 *
 * listening → hearing (your words appear while you speak) → thinking → working (JARVIS
 * drives the PC; steps are not read out) → speaking (the result, or a question) →
 * listening again. Approvals are still tapped on the phone: JARVIS says what it wants to
 * do and waits.
 *
 * Your words come from the speech recognition of the phone. Where there is none, the
 * sentence is recorded and the PC writes it down.
 *
 * Talk while JARVIS works or speaks, or tap, and it stops and listens; the task waits and
 * then goes on with what you said. Tap while it listens, or stay quiet for 15 s, to end
 * the conversation.
 */
export type TalkPhase =
  | 'off'
  | 'listening'
  | 'hearing'
  | 'thinking'
  | 'working'
  | 'approval'
  | 'speaking';

/** What a tap interrupts. */
export const INTERRUPTIBLE: ReadonlySet<TalkPhase> = new Set(['working', 'approval', 'speaking'] as const);

const RECORDING: RecordingOptions = { ...VOICE_RECORDING, isMeteringEnabled: true };
const POLL_MS = 150;
/** Interrupted, but then nothing was said: JARVIS goes on. */
const CHANGED_MIND_MS = 8_000;
const AGAIN_MS = 300;
/** Ears that close at once, several times in a row, do not work here. */
const TOO_SHORT_MS = 400;
const TOO_OFTEN = 4;
/** Where listening makes a sound each time, JARVIS only listens in so often while it works. */
const BEEPS_ALLOWED = 2;
/** What JARVIS said is still in the room, and in the recogniser. */
const ECHO_MS = 2_500;
const TURNS_KEPT = 6;

const isOver = (task: Task) => (TERMINAL_TASK_STATES as readonly string[]).includes(task.state);
const isWhole = (text: string) => isSimple(text, store.getState().simple);
const refusedWith = (e: unknown, code: string) => e instanceof AgentRequestError && e.code === code;

/** For the recogniser of the phone, which knows one language at a time. */
function earsLanguage(): string {
  const chosen = chosenLanguage();
  const own = phoneLanguage();
  return !chosen || own.split('-')[0] === chosen ? own : speechVoice('', chosen);
}

export function useConversation() {
  const recorder = useAudioRecorder(RECORDING);
  const [phase, setPhaseState] = useState<TalkPhase>('off');
  const [words, setWords] = useState<string | null>(null); // while you speak
  const [heard, setHeard] = useState<string | null>(null);
  const [reply, setReply] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hint, setHint] = useState<string | null>(null);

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
  const startingRef = useRef<Promise<void> | null>(null);
  const endingRef = useRef<Promise<void> | null>(null);

  const speakerRef = useRef<Speaker | null>(null);
  const saidRef = useRef({ text: '', until: 0 });
  const earsRef = useRef<Live | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined); // of the ears
  const noEars = useRef(false); // the phone cannot write down what it hears
  const notOver = useRef(false); // or not while JARVIS speaks
  const shortRef = useRef(0);
  const roundsRef = useRef(0);
  const roomRef = useRef<number | undefined>(undefined);
  const byHandRef = useRef<(() => void) | null>(null);
  const askingRef = useRef<AbortController | null>(null);
  const turnsRef = useRef<Turn[]>([]);
  const quickRef = useRef(false); // the PC does not know what was said last
  // You are talking in the middle of JARVIS's work: it says nothing until that is over.
  const [interrupted, setInterruptedState] = useState(false);
  const interruptedRef = useRef(false);
  const pausedRef = useRef<string | null>(null); // the task that waits for it
  const setInterrupted = (on: boolean) => {
    interruptedRef.current = on;
    setInterruptedState(on);
  };

  const setPhase = (p: TalkPhase) => {
    phaseRef.current = p;
    setPhaseState(p);
  };

  const clearPoll = () => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = null;
    byHandRef.current = null;
    setHint(null);
    showLevel(0);
  };

  const closeEars = () => {
    clearTimeout(timerRef.current);
    earsRef.current?.stop();
    earsRef.current = null;
    showLevel(0);
  };

  const hush = () => {
    const speaker = speakerRef.current;
    if (!speaker) return;
    saidRef.current = { text: speaker.said, until: Date.now() + ECHO_MS };
    speakerRef.current = null;
    speaker.stop();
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

  /** The task JARVIS is on, also one that was typed or started on the PC. */
  const runningTask = (): Task | undefined => {
    const s = store.getState();
    const mine = taskRef.current ? s.tasks[taskRef.current] : undefined;
    const task = mine && !isOver(mine) ? mine : s.currentTaskId ? s.tasks[s.currentTaskId] : undefined;
    return task && !isOver(task) ? task : undefined;
  };
  const approvalOf = (task: Task) =>
    Object.values(store.getState().approvals).find((a) => a.task_id === task.task_id);

  /** Interrupted work that can go on without a word from you. */
  const waits = () => interruptedRef.current && ![undefined, 'needs_user_input'].includes(runningTask()?.state);

  const canHearWords = () => talkSettings().live && !noEars.current && earsThere();

  // These call each other; refs keep them in sync.
  const listenRef = useRef<() => Promise<void>>(async () => undefined);
  const endRef = useRef<() => Promise<void>>(async () => undefined);
  const hearRef = useRef<(text: string) => Promise<void>>(async () => undefined);

  /** JARVIS stops talking and waits, so that you can. */
  const interrupt = () => {
    hush();
    askingRef.current?.abort();
    setInterrupted(true);
    const task = runningTask();
    if (!task || ['paused', 'connection_lost', 'needs_user_input'].includes(task.state) || approvalOf(task)) return;
    pausedRef.current = task.task_id;
    void taskCommand('task.pause', task.task_id).catch(() => undefined);
  };

  const unpause = () => {
    const id = pausedRef.current;
    pausedRef.current = null;
    if (id) void taskCommand('task.resume', id).catch(() => undefined);
  };

  /** Listens while JARVIS works or speaks. Its own voice does not count. */
  const listenOver = useCallback(() => {
    if (!activeRef.current || earsRef.current || notOver.current) return;
    if (!talkSettings().interrupt || !canHearWords()) return;
    if (BEEPS && roundsRef.current >= BEEPS_ALLOWED) return;
    roundsRef.current += 1;
    const gen = genRef.current;
    const since = Date.now();
    let echo = '';
    let mine = false;
    const own = (w: string) => {
      const now = speakerRef.current?.said ?? (Date.now() < saidRef.current.until ? saidRef.current.text : '');
      return now !== '' && isEcho(w, now);
    };
    const without = (w: string) => (echo.includes(' ') && w.startsWith(echo) ? w.slice(echo.length).trim() || w : w);
    earsRef.current = listenLive(earsLanguage(), {
      onWords: (w) => {
        if (!mine && own(w)) {
          echo = w;
          return;
        }
        if (!mine) {
          mine = true;
          interrupt();
          setPhase('hearing');
        }
        setWords(without(w));
        showLevel(0.6);
      },
      onLevel: (loud) => {
        if (mine) showLevel(loud);
      },
      onSentence: (w) => {
        earsRef.current = null;
        if (mine) void hearRef.current(without(w));
        else again();
      },
      onEnd: (why) => {
        earsRef.current = null;
        shortRef.current = Date.now() - since < TOO_SHORT_MS ? shortRef.current + 1 : 0;
        if (why !== 'quiet' || shortRef.current >= TOO_OFTEN) notOver.current = true;
        else again();
      },
    }, isWhole);
    const again = () => {
      timerRef.current = setTimeout(() => {
        if (gen === genRef.current && INTERRUPTIBLE.has(phaseRef.current)) listenOver();
      }, AGAIN_MS);
    };
  }, [showLevel]);

  const startSpeaking = useCallback(
    (then: () => void): Speaker => {
      hush();
      const gen = genRef.current;
      setPhase('speaking');
      // Listening at the same time has its own way to use the loudspeaker.
      const both = talkSettings().interrupt && canHearWords() && !notOver.current;
      const speaker = createSpeaker(
        both ? Promise.resolve() : setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }),
        (text) => speechVoice(text, langRef.current),
        () => {
          if (gen !== genRef.current || speakerRef.current !== speaker) return;
          hush();
          then();
        },
      );
      speakerRef.current = speaker;
      listenOver();
      return speaker;
    },
    [listenOver],
  );

  const say = useCallback(
    (text: string, then: () => void) => {
      setReply(text);
      if (!text) {
        then();
        return;
      }
      const speaker = startSpeaking(then);
      speaker.add(text);
      speaker.close();
    },
    [startSpeaking],
  );

  const remember = (jarvis: string) => {
    const last = turnsRef.current[turnsRef.current.length - 1];
    if (last) last.jarvis = jarvis;
  };

  /** The AI key of this phone answers at once. Null when it did; otherwise what the PC is to do. */
  const answerHere = async (text: string, live: () => boolean): Promise<string | null> => {
    const { routines, simple } = store.getState();
    if (isSimple(text, simple)) return text;
    const plain = normalizeUtterance(text);
    const saved = routines.some((r) => plain.includes(normalizeUtterance(r.name)));
    if (!phoneService() || saved || (!quickRef.current && isWork(text))) return text;
    const ctrl = new AbortController();
    askingRef.current = ctrl;
    const before = turnsRef.current.slice(0, -1).filter((x) => x.jarvis);
    let speaker: Speaker | null = null;
    let read = 0;
    const tell = (soFar: string, all: boolean) => {
      if (!live() || ctrl.signal.aborted) return;
      setReply(soFar);
      speaker ??= startSpeaking(() => void listenRef.current());
      const { ready } = all ? { ready: soFar.slice(read) } : sentences(soFar.slice(read));
      read += ready.length;
      if (ready) speaker.add(ready);
      if (all) speaker.close();
    };
    let soFar = '';
    try {
      const answer = await askPhoneAi(
        text,
        before,
        (now) => {
          soFar = now;
          tell(now, false);
        },
        ctrl.signal,
      );
      if (answer.kind === 'pc') return (quickRef.current && answer.request) || text;
      remember(answer.text);
      quickRef.current = true;
      tell(answer.text, true);
      return null;
    } catch {
      if (ctrl.signal.aborted) return null;
      if (!soFar) return text; // the PC has its own AI
      remember(soFar);
      tell(soFar, true);
      return null;
    }
  };

  /** A new task, also right after an old one was cancelled. */
  const submit = async (text: string, language: Language | null, tries = 0) => {
    for (let n = 0; ; n++) {
      try {
        const ev = await submitTask(text, 'voice', language);
        if (ev.type === 'task_created') taskRef.current = ev.payload.task.task_id;
        quickRef.current = false;
        return;
      } catch (e) {
        if (n >= tries || !refusedWith(e, 'BUSY')) throw e;
        await new Promise((r) => setTimeout(r, AGAIN_MS));
      }
    }
  };

  /** One whole sentence of yours. */
  const hear = useCallback(
    async (text: string) => {
      const gen = genRef.current;
      const live = () => gen === genRef.current && activeRef.current;
      closeEars();
      roundsRef.current = 0;
      setPhase('thinking');
      setError(null);
      setWords(null);
      setHeard(text);
      setReply(null); // it belongs to the request before
      const language = langRef.current;
      const task = runningTask();
      if (!task) taskRef.current = null;
      const paused = pausedRef.current;
      pausedRef.current = null;
      setInterrupted(false);
      try {
        if (isStopCommand(text)) {
          await emergencyStop();
          // Nothing runs until Resume is pressed, so don't keep listening.
          if (live()) say(phrasesFor(language).stopped, () => void endRef.current());
          return;
        }
        const approval = task && approvalOf(task);
        if (approval && isYes(text)) {
          say(approvalPrompt(approval, language), () => setPhase(approvalOf(task) ? 'approval' : 'working'));
          return;
        }
        turnsRef.current = [...turnsRef.current, { you: text, jarvis: '' }].slice(-TURNS_KEPT);
        if (!task) {
          const forPc = await answerHere(text, live);
          if (forPc === null || !live()) return;
          await submit(forPc, language);
        } else if (task.state === 'needs_user_input') {
          await answerTask(task.task_id, text);
        } else if (store.getState().status?.can_interrupt) {
          taskRef.current = task.task_id;
          await sayToTask(task.task_id, text).catch((e) => {
            if (!refusedWith(e, 'TASK_NOT_FOUND')) throw e;
            return submit(text, language); // it was just finished
          });
        } else {
          // A PC before 0.13: what it was doing makes room.
          await taskCommand('task.cancel', task.task_id);
          await submit(text, language, 15);
        }
        if (!live()) return;
        setPhase('working');
        listenOver();
      } catch (e) {
        if (!live()) return;
        if (paused) void taskCommand('task.resume', paused).catch(() => undefined);
        const msg = describeError(e);
        setError(msg);
        say(msg, () => void listenRef.current());
      }
    },
    [say, listenOver],
  );
  hearRef.current = hear;

  /** The recording goes to the PC, which writes down what was said. */
  const handleRecording = useCallback(async () => {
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
      if (!live()) return;
      const text = r.text.trim();
      if (!text) {
        void listenRef.current();
        return;
      }
      langRef.current = chosenLanguage() ?? r.language;
      await hear(text);
    } catch (e) {
      if (!live()) return;
      unpause();
      setInterrupted(false);
      const msg = describeError(e);
      setError(msg);
      say(msg, () => void listenRef.current());
    } finally {
      if (uri) void deleteFile(uri);
    }
  }, [recorder, say, hear, stopRecorder]);

  /** You interrupted JARVIS and then said nothing: it goes on. */
  const goOn = useCallback(() => {
    unpause();
    setInterrupted(false);
    const task = runningTask();
    if (!task) return void listenRef.current();
    setPhase(approvalOf(task) ? 'approval' : 'working');
    listenOver();
  }, [listenOver]);

  const nobodySpoke = useCallback(() => {
    if (waits()) goOn();
    else void endRef.current();
  }, [goOn]);

  /** The words appear on the screen while they are spoken. */
  const listenToWords = useCallback(() => {
    const gen = genRef.current;
    const until = Date.now() + (interruptedRef.current ? CHANGED_MIND_MS : NO_SPEECH_TIMEOUT_MS);
    setPhase('listening');
    setWords(null);
    langRef.current = chosenLanguage() ?? (earsLanguage().split('-')[0] || null);
    const open = () => {
      if (gen !== genRef.current || phaseRef.current !== 'listening') return;
      const since = Date.now();
      const next = (ms: number, then: () => void) => {
        clearTimeout(timerRef.current);
        timerRef.current = setTimeout(then, ms);
      };
      // Safari can listen for ever without a word to say about it.
      next(Math.max(0, until - since), () => {
        closeEars();
        nobodySpoke();
      });
      earsRef.current = listenLive(earsLanguage(), {
        onWords: (w) => {
          clearTimeout(timerRef.current);
          shortRef.current = 0;
          setPhase('hearing');
          setWords(w);
          showLevel(0.6);
        },
        onLevel: showLevel,
        onSentence: (w) => {
          earsRef.current = null;
          void hearRef.current(w);
        },
        onEnd: (why) => {
          earsRef.current = null;
          showLevel(0);
          shortRef.current = Date.now() - since < TOO_SHORT_MS ? shortRef.current + 1 : 0;
          if (why === 'quiet' && shortRef.current < TOO_OFTEN) {
            const left = until - Date.now();
            next(Math.min(AGAIN_MS, Math.max(0, left)), left > 0 ? open : nobodySpoke);
          } else {
            clearTimeout(timerRef.current);
            noEars.current = true;
            void listenRef.current();
          }
        },
      }, isWhole);
    };
    open();
  }, [nobodySpoke, showLevel]);

  const listen = useCallback(async () => {
    if (!activeRef.current) return;
    const gen = genRef.current;
    closeEars();
    roundsRef.current = 0;
    if (canHearWords()) {
      listenToWords();
      return;
    }
    try {
      const starting = startRecorder();
      startingRef.current = starting;
      await starting;
    } catch (e) {
      if (gen !== genRef.current) return;
      setError(describeError(e));
      unpause();
      setInterrupted(false);
      activeRef.current = false;
      setPhase('off');
      return;
    }
    // Ended while the microphone was starting: end() is waiting to stop it.
    if (gen !== genRef.current) return;
    setPhase('listening');
    const vad = new SilenceDetector(roomRef.current);
    clearPoll();
    const finish = () => {
      roomRef.current = vad.room;
      clearPoll();
      void handleRecording();
    };
    pollRef.current = setInterval(() => {
      const { metering } = recorder.getStatus();
      const now = Date.now();
      showLevel(loudness(metering));
      const st = vad.feed(metering, now);
      if (!byHandRef.current && vad.isDead(now)) {
        // This browser does not tell how loud it is, so it cannot know when you are done.
        byHandRef.current = finish;
        setPhase('hearing');
        setHint(t('Talk, then tap when you are done.'));
      }
      if (st === 'speaking' && phaseRef.current === 'listening') setPhase('hearing');
      if (st === 'done' || (st === 'no_speech' && byHandRef.current)) finish();
      else if (st === 'no_speech') {
        roomRef.current = vad.room;
        if (waits()) {
          const { uri } = recorder;
          void stopRecorder().then(() => {
            if (uri) void deleteFile(uri);
            if (gen === genRef.current) goOn();
          });
        } else void endRef.current();
      }
    }, POLL_MS);
  }, [recorder, startRecorder, stopRecorder, handleRecording, listenToWords, goOn, showLevel]);
  listenRef.current = listen;

  const start = useCallback(async () => {
    if (activeRef.current) return;
    activeRef.current = true;
    const gen = ++genRef.current;
    langRef.current = chosenLanguage();
    noEars.current = false;
    notOver.current = false;
    shortRef.current = 0;
    turnsRef.current = [];
    quickRef.current = false;
    // Safari only lets a page talk later if it first spoke during a tap.
    if (Platform.OS === 'web') Speech.speak(' ', { volume: 0 });
    setError(null);
    await endingRef.current?.catch(() => undefined);
    let granted = false;
    try {
      // Asked for its own part of the phone; without it the sentence is recorded.
      if (canHearWords() && !(await mayListen())) noEars.current = true;
      granted = canHearWords() || (await requestRecordingPermissionsAsync()).granted;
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
    setWords(null);
    askingRef.current?.abort();
    closeEars();
    hush();
    quiet();
    unpause();
    setInterrupted(false);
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

  /** The talk button during a conversation. */
  const tap = useCallback(() => {
    if (byHandRef.current) byHandRef.current();
    else if (INTERRUPTIBLE.has(phaseRef.current)) {
      closeEars();
      interrupt();
      void listen();
    } else void end();
  }, [end, listen]);

  // Follow the task JARVIS is working on: speak approvals, questions, results.
  const task = useAppState((s) => (taskRef.current ? s.tasks[taskRef.current] : undefined));
  const approvals = useAppState((s) => s.approvals);
  useEffect(() => {
    if (!task || !activeRef.current || interrupted) return;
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
    const done = isOver(task);
    if ((done || task.state === 'needs_user_input') && !spokenFor.current.has(key)) {
      spokenFor.current.add(key);
      if (done) taskRef.current = null;
      const text = spokenReply(task, langRef.current);
      remember(text);
      say(text, () => void listenRef.current());
    }
  }, [task, approvals, say, interrupted]);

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
      askingRef.current?.abort();
      clearPoll();
      closeEars();
      hush();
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

  return { phase, words, heard, reply, error, hint, level, start, tap, end, active: phase !== 'off' };
}
