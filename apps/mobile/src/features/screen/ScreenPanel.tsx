import { useEffect, useMemo, useRef, useState, type ComponentRef } from 'react';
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
  describeError,
  manualInput,
  releaseControl,
  takeControl,
} from '../../services/session';
import { useAppState } from '../../state/store';
import { Button, Card, ErrorText, Input, Muted, styles } from '../../ui/components';
import { Glass } from '../../ui/Glass';
import { Icon } from '../../ui/Icon';
import { colors, radius } from '../../ui/theme';
import { movePointer, screenCenter, screenToView, scrollNotches, viewToScreen } from './coords';
import { CursorMarker, FullScreen } from './FullScreen';
import { InputQueue } from './inputQueue';
import { PICTURE_MOUSE, usePictureMouse } from './pictureMouse';
import { Touchpad, type TouchpadHandlers } from './Touchpad';
import { useLiveScreen } from './useLiveScreen';

export { REFRESH_MS, SCREEN_MAX_WIDTH } from './useLiveScreen';
const SCROLL_NOTCHES = 3;

type TapMode = 'click' | 'double' | 'right';
const TAP_MODES: Array<{ mode: TapMode; label: string }> = [
  { mode: 'click', label: 'Click' },
  { mode: 'double', label: 'Double' },
  { mode: 'right', label: 'Right' },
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
export function ScreenPanel({
  onTouchpadActive,
}: {
  /** Lets the page stop scrolling while a finger is on the touchpad. */
  onTouchpadActive?: (active: boolean) => void;
} = {}) {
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
  const [full, setFull] = useState(false);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const cursorRef = useRef<{ x: number; y: number } | null>(null);
  const scrollRest = useRef(0);
  const shotRef = useRef(shot);
  shotRef.current = shot;
  const inControl = owner === 'human';

  const { refresh, kick, error: screenError } = useLiveScreen(auto);

  // Every input goes through one queue: moves are merged, clicks keep their
  // order, and the picture refreshes right after each click, key or scroll.
  const kickRef = useRef(kick);
  kickRef.current = kick;
  const queue = useMemo(
    () =>
      new InputQueue(
        (p) => manualInput(p),
        (e) => setError(describeError(e)),
        (p) => {
          if (p.tool !== 'mouse_move') kickRef.current(p.tool === 'mouse_scroll' ? 0 : 150);
        },
      ),
    [],
  );
  useEffect(() => {
    if (!inControl) queue.clear();
  }, [inControl, queue]);

  const placeCursor = (pt: { x: number; y: number }) => {
    cursorRef.current = pt;
    setCursor(pt);
  };
  const currentCursor = () => {
    const s0 = shotRef.current;
    if (!cursorRef.current && s0) placeCursor(screenCenter(s0));
    return cursorRef.current;
  };
  const clickAtCursor = (button: 'left' | 'right', count: 1 | 2) => {
    const pt = currentCursor();
    if (!inControl || !pt) return;
    setError(null);
    queue.push({ tool: 'mouse_click', args: { x: pt.x, y: pt.y, button, count } });
  };
  const pad: TouchpadHandlers = {
    onMove: (dx, dy, padWidth) => {
      const s0 = shotRef.current;
      const pt = currentCursor();
      if (!inControl || !s0 || !pt) return;
      const next = movePointer(pt, dx, dy, padWidth, s0);
      if (next.x === pt.x && next.y === pt.y) return;
      placeCursor(next);
      queue.push({ tool: 'mouse_move', args: next });
    },
    onScroll: (_dx, dy) => {
      const pt = currentCursor();
      if (!inControl || !pt) return;
      const { notches, rest } = scrollNotches(scrollRest.current + dy);
      scrollRest.current = rest;
      if (notches !== 0) queue.push({ tool: 'mouse_scroll', args: { x: pt.x, y: pt.y, notches } });
    },
    onTap: (fingers) => clickAtCursor(fingers >= 2 ? 'right' : 'left', 1),
  };
  const send = (p: ManualInputPayload) => {
    setError(null);
    queue.push(p);
  };
  useEffect(() => {
    if (screenError) setError(screenError);
  }, [screenError]);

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

  const clickPicture = (viewX: number, viewY: number, right: boolean, repeat: boolean) => {
    if (!inControl || !shot) return;
    // The second half of a double-click must land on the same spot as the first.
    const pt = repeat && lastTap ? lastTap : viewToScreen(viewX, viewY, shot, layout);
    if (!pt) return;
    setLastTap(pt);
    placeCursor(pt);
    send({
      tool: 'mouse_click',
      args: {
        x: pt.x,
        y: pt.y,
        button: right || tapMode === 'right' ? 'right' : 'left',
        count: tapMode === 'double' ? 2 : 1,
      },
    });
    if (tapMode !== 'click') setTapMode('click'); // one-shot, like a long-press menu
  };
  const onTap = (e: GestureResponderEvent) =>
    clickPicture(e.nativeEvent.locationX, e.nativeEvent.locationY, false, false);

  const picture = useRef<ComponentRef<typeof View>>(null);
  usePictureMouse(picture, inControl && shot !== null, {
    onClick: (x, y, button, repeat) => clickPicture(x, y, button === 'right', repeat),
    onWheel: (x, y, dy) => {
      const pt = shot ? viewToScreen(x, y, shot, layout) : null;
      if (!pt) return;
      const { notches, rest } = scrollNotches(scrollRest.current + dy);
      scrollRest.current = rest;
      if (notches !== 0) queue.push({ tool: 'mouse_scroll', args: { x: pt.x, y: pt.y, notches } });
    },
  });

  const onLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    setLayout({ viewWidth: width, viewHeight: height });
  };

  const aspect = shot ? shot.width / shot.height : 16 / 9;
  const marker = shot && cursor ? screenToView(cursor, shot, layout) : null;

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

      <View>
        <Pressable
          onPress={PICTURE_MOUSE ? undefined : onTap}
          disabled={!inControl}
          style={{
            borderRadius: radius.md,
            overflow: 'hidden',
            borderWidth: 2,
            borderColor: inControl ? colors.amber : 'transparent',
          }}
        >
          {/* locationX/Y are relative to this view (the Image fills it exactly). */}
          <View
            ref={picture}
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
            {marker && inControl ? <CursorMarker x={marker.x} y={marker.y} /> : null}
          </View>
        </Pressable>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Full screen"
          onPress={() => setFull(true)}
          hitSlop={8}
          style={({ pressed }) => ({ position: 'absolute', right: 10, top: 10, opacity: pressed ? 0.6 : 1 })}
        >
          <Glass
            interactive
            style={{
              flexDirection: 'row',
              alignItems: 'center',
              gap: 6,
              paddingHorizontal: 12,
              minHeight: 36,
              borderRadius: 18,
              overflow: 'hidden',
            }}
          >
            <Icon name="expand" size={16} />
            <Text style={{ color: colors.text, fontWeight: '600', fontSize: 14 }}>Full screen</Text>
          </Glass>
        </Pressable>
      </View>
      <Muted>
        {inControl
          ? `You have control. Use the touchpad below, or tap the picture to ${tapMode === 'right' ? 'right-click' : tapMode === 'double' ? 'double-click' : 'click'} there.${lastTap ? ` Last: ${lastTap.x}, ${lastTap.y}` : ''}`
          : 'View only. Take control to click and type (the AI pauses).'}
      </Muted>

      {inControl ? (
        <View style={{ gap: 8 }}>
          <Touchpad
            {...pad}
            onActive={onTouchpadActive}
            style={{
              height: 190,
              borderRadius: 14,
              backgroundColor: colors.cardHi,
              borderWidth: 1,
              borderColor: colors.border,
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Text
              selectable={false}
              pointerEvents="none"
              style={{ color: colors.muted, fontSize: 13, lineHeight: 20, textAlign: 'center' }}
            >
              {'Touchpad\nDrag to move · Tap to click\nTwo fingers: drag to scroll, tap to right-click'}
            </Text>
          </Touchpad>
          <View style={{ flexDirection: 'row', gap: 6 }}>
            <PadButton label="Left click" onPress={() => clickAtCursor('left', 1)} flex={2} />
            <PadButton label="Double" onPress={() => clickAtCursor('left', 2)} flex={1} />
            <PadButton label="Right click" onPress={() => clickAtCursor('right', 1)} flex={2} />
          </View>
        </View>
      ) : null}
      {/* Below the touchpad, so a message never shifts the pad under a finger. */}
      <ErrorText>{error}</ErrorText>

      {inControl ? (
        <Card>
          <Muted>Tapping the picture does:</Muted>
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
                send({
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
                send({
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
              onPress={() => {
                // Newlines would act as Enter; the agent rejects control chars.
                const clean = text.replace(/[\r\n\t]/g, ' ');
                if (!clean) return;
                send({ tool: 'keyboard_type', args: { text: clean } });
                setText('');
              }}
            />
            <Button
              title="Enter"
              variant="secondary"
              onPress={() => send({ tool: 'keyboard_press', args: { key: 'enter' } })}
            />
            <Button
              title="Bksp"
              variant="secondary"
              onPress={() => send({ tool: 'keyboard_press', args: { key: 'backspace' } })}
            />
          </View>
          <View style={[styles.row, { flexWrap: 'wrap' }]}>
            {KEYS.map((k) => (
              <Button
                key={k.key}
                title={k.label}
                variant="secondary"
                style={{ minWidth: 52, paddingHorizontal: 10 }}
                onPress={() => send({ tool: 'keyboard_press', args: { key: k.key } })}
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
                onPress={() => send({ tool: 'keyboard_hotkey', args: { keys: h.keys } })}
              />
            ))}
          </View>
        </Card>
      ) : null}
      <FullScreen
        visible={full}
        onClose={() => setFull(false)}
        shot={shot}
        cursor={cursor}
        inControl={inControl}
        handlers={pad}
        onClick={clickAtCursor}
      />
      {shot ? (
        <Text style={{ color: colors.muted, fontSize: 13 }}>
          Monitor {shot.monitor} · {shot.width}×{shot.height} · scale {shot.scale.toFixed(3)}
        </Text>
      ) : null}
    </View>
  );
}

/** The wide buttons under the touchpad, like a laptop's. */
function PadButton({ label, onPress, flex }: { label: string; onPress: () => void; flex: number }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      style={({ pressed }) => ({
        flex,
        height: 54,
        borderRadius: 12,
        alignItems: 'center',
        justifyContent: 'center',
        backgroundColor: pressed ? colors.accentSoft : colors.card,
        borderWidth: 1,
        borderColor: colors.border,
      })}
    >
      <Text style={{ color: colors.text, fontWeight: '700' }}>{label}</Text>
    </Pressable>
  );
}
