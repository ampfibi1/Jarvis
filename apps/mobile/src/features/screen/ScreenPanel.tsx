import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Image,
  Pressable,
  Text,
  View,
  type GestureResponderEvent,
  type LayoutChangeEvent,
} from 'react-native';

import { MAX_KEYBOARD_TYPE_LEN, type ManualInputPayload } from '../../protocol/types';
import {
  captureScreen,
  describeError,
  manualInput,
  releaseControl,
  takeControl,
} from '../../services/session';
import { useAppState } from '../../state/store';
import { Button, Card, ErrorText, Input, Muted, styles } from '../../ui/components';
import { colors } from '../../ui/theme';
import { screenCenter, viewToScreen } from './coords';

export const SCREEN_MAX_WIDTH = 1280;
export const REFRESH_MS = 1000;
const SCROLL_NOTCHES = 3;

type TapMode = 'click' | 'double' | 'right';
const TAP_MODES: Array<{ mode: TapMode; label: string }> = [
  { mode: 'click', label: 'Click' },
  { mode: 'double', label: 'Double' },
  { mode: 'right', label: 'Right-click' },
];
/** Keys and shortcuts the agent allows in manual control (see tools/keys.py, policy.py). */
const KEYS: Array<{ key: string; label: string }> = [
  { key: 'esc', label: 'Esc' },
  { key: 'tab', label: 'Tab' },
  { key: 'up', label: '↑' },
  { key: 'down', label: '↓' },
  { key: 'left', label: '←' },
  { key: 'right', label: '→' },
  { key: 'delete', label: 'Del' },
];
const HOTKEYS: Array<{ keys: string[]; label: string }> = [
  { keys: ['ctrl', 'c'], label: 'Copy' },
  { keys: ['ctrl', 'v'], label: 'Paste' },
  { keys: ['ctrl', 'z'], label: 'Undo' },
  { keys: ['ctrl', 'a'], label: 'Select all' },
];

/**
 * Live-ish screen preview (pull model: screen.capture every 2 s while the
 * screen is focused) plus manual control while the human owns control.
 */
export function ScreenPanel() {
  const shot = useAppState((s) => s.screenshot);
  const owner = useAppState((s) => s.controlOwner);
  const online = useAppState((s) => s.connection === 'online');
  const [layout, setLayout] = useState({ viewWidth: 0, viewHeight: 0 });
  const [auto, setAuto] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [lastTap, setLastTap] = useState<{ x: number; y: number } | null>(null);
  const [tapMode, setTapMode] = useState<TapMode>('click');
  const inFlight = useRef(false);
  const inControl = owner === 'human';

  const refresh = useCallback(async () => {
    if (inFlight.current) return; // never stack captures
    inFlight.current = true;
    try {
      await captureScreen(SCREEN_MAX_WIDTH);
      setError(null);
    } catch (e) {
      setError(describeError(e));
    } finally {
      inFlight.current = false;
    }
  }, []);

  // Auto-refresh only while this screen is focused and the socket is online.
  useFocusEffect(
    useCallback(() => {
      if (!auto || !online) return undefined;
      void refresh();
      const t = setInterval(() => void refresh(), REFRESH_MS);
      return () => clearInterval(t);
    }, [auto, online, refresh]),
  );

  useEffect(() => {
    if (!online) inFlight.current = false;
  }, [online]);

  const act = async (key: string, fn: () => Promise<unknown>) => {
    setBusy(key);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(null);
    }
  };

  const sendInput = (p: ManualInputPayload) => act(p.tool, () => manualInput(p));

  const onTap = (e: GestureResponderEvent) => {
    if (!inControl || !shot) return;
    const pt = viewToScreen(e.nativeEvent.locationX, e.nativeEvent.locationY, shot, layout);
    if (!pt) return;
    setLastTap(pt);
    void sendInput({
      tool: 'mouse_click',
      args: {
        x: pt.x,
        y: pt.y,
        button: tapMode === 'right' ? 'right' : 'left',
        count: tapMode === 'double' ? 2 : 1,
      },
    });
    if (tapMode !== 'click') setTapMode('click'); // one-shot, like a long-press menu
  };

  const onLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    setLayout({ viewWidth: width, viewHeight: height });
  };

  const aspect = shot ? shot.width / shot.height : 16 / 9;

  return (
    <View style={{ gap: 12 }}>
      <View style={styles.row}>
        {inControl ? (
          <Button
            title="Give back to AI"
            variant="secondary"
            style={{ flex: 1 }}
            busy={busy === 'release'}
            onPress={() => void act('release', releaseControl)}
          />
        ) : (
          <Button
            title="Take control"
            style={{ flex: 1 }}
            busy={busy === 'take'}
            disabled={!online}
            onPress={() => void act('take', takeControl)}
          />
        )}
        <Button
          title={auto ? 'Auto: on' : 'Auto: off'}
          variant="secondary"
          onPress={() => setAuto((a) => !a)}
        />
        <Button title="Refresh" variant="secondary" disabled={!online} onPress={() => void refresh()} />
      </View>

      <Pressable
        onPress={onTap}
        disabled={!inControl}
        style={{
          borderRadius: 8,
          overflow: 'hidden',
          borderWidth: 2,
          borderColor: inControl ? colors.amber : 'transparent',
        }}
      >
        {/* locationX/Y are relative to this view (the Image fills it exactly). */}
        <View
          onLayout={onLayout}
          pointerEvents="box-only"
          style={{ width: '100%', aspectRatio: aspect, backgroundColor: '#000' }}
        >
          {shot ? (
            <Image
              source={{ uri: `data:${shot.mime};base64,${shot.image_base64}` }}
              style={{ width: '100%', height: '100%' }}
              resizeMode="contain"
              fadeDuration={0}
            />
          ) : (
            <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
              <Muted>{online ? 'Loading screen…' : 'Offline'}</Muted>
            </View>
          )}
        </View>
      </Pressable>
      <Muted>
        {inControl
          ? `You have control. Tap the image to ${tapMode === 'right' ? 'right-click' : tapMode === 'double' ? 'double-click' : 'click'}.${lastTap ? ` Last: ${lastTap.x}, ${lastTap.y}` : ''}`
          : 'View only. Take control to click and type (the AI pauses).'}
      </Muted>
      <ErrorText>{error}</ErrorText>

      {inControl ? (
        <Card>
          <View style={styles.row}>
            {TAP_MODES.map((m) => (
              <Button
                key={m.mode}
                title={m.label}
                variant={tapMode === m.mode ? 'primary' : 'secondary'}
                style={{ flex: 1 }}
                onPress={() => setTapMode(m.mode)}
              />
            ))}
          </View>
          <View style={styles.row}>
            <Button
              title="Scroll up"
              variant="secondary"
              style={{ flex: 1 }}
              disabled={!shot}
              onPress={() =>
                shot &&
                void sendInput({
                  tool: 'mouse_scroll',
                  args: { ...screenCenter(shot), notches: SCROLL_NOTCHES },
                })
              }
            />
            <Button
              title="Scroll down"
              variant="secondary"
              style={{ flex: 1 }}
              disabled={!shot}
              onPress={() =>
                shot &&
                void sendInput({
                  tool: 'mouse_scroll',
                  args: { ...screenCenter(shot), notches: -SCROLL_NOTCHES },
                })
              }
            />
          </View>
          <Input
            value={text}
            onChangeText={setText}
            placeholder="Type on the PC…"
            maxLength={MAX_KEYBOARD_TYPE_LEN}
          />
          <View style={styles.row}>
            <Button
              title="Type"
              style={{ flex: 1 }}
              disabled={!text}
              busy={busy === 'keyboard_type'}
              onPress={async () => {
                // Newlines would act as Enter; the agent rejects control chars.
                const clean = text.replace(/[\r\n\t]/g, ' ');
                if (!clean) return;
                await sendInput({ tool: 'keyboard_type', args: { text: clean } });
                setText('');
              }}
            />
            <Button
              title="Enter"
              variant="secondary"
              onPress={() => void sendInput({ tool: 'keyboard_press', args: { key: 'enter' } })}
            />
            <Button
              title="Bksp"
              variant="secondary"
              onPress={() => void sendInput({ tool: 'keyboard_press', args: { key: 'backspace' } })}
            />
          </View>
          <View style={[styles.row, { flexWrap: 'wrap' }]}>
            {KEYS.map((k) => (
              <Button
                key={k.key}
                title={k.label}
                variant="secondary"
                style={{ minWidth: 52, paddingHorizontal: 10 }}
                onPress={() => void sendInput({ tool: 'keyboard_press', args: { key: k.key } })}
              />
            ))}
          </View>
          <View style={[styles.row, { flexWrap: 'wrap' }]}>
            {HOTKEYS.map((h) => (
              <Button
                key={h.label}
                title={h.label}
                variant="secondary"
                style={{ flexGrow: 1 }}
                onPress={() => void sendInput({ tool: 'keyboard_hotkey', args: { keys: h.keys } })}
              />
            ))}
          </View>
        </Card>
      ) : null}
      {shot ? (
        <Text style={{ color: colors.muted, fontSize: 11 }}>
          Monitor {shot.monitor} · {shot.width}×{shot.height} · scale {shot.scale.toFixed(3)}
        </Text>
      ) : null}
    </View>
  );
}
