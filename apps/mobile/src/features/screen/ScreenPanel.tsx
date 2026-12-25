import { useEffect, useMemo, useRef, useState, type ComponentRef } from 'react';
import {
  Image,
  Pressable,
  StyleSheet,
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
import {
  Button,
  Card,
  Dot,
  ErrorText,
  IconButton,
  Input,
  Segmented,
  styles,
  useControlHeight,
} from '../../ui/components';
import { FadeIn } from '../../ui/FadeIn';
import { Tap } from '../../ui/Tap';
import { colors, font, radius, space, type } from '../../ui/theme';
import { useLayout } from '../../ui/useLayout';
import { movePointer, screenCenter, screenToView, scrollNotches, viewToScreen } from './coords';
import { CursorMarker, FullScreen } from './FullScreen';
import { InputQueue } from './inputQueue';
import { PICTURE_MOUSE, usePictureMouse } from './pictureMouse';
import { Touchpad, type TouchpadHandlers } from './Touchpad';
import { useLiveScreen } from './useLiveScreen';
import { fromLeft, later, t } from '../../i18n/language';

export { REFRESH_MS, SCREEN_MAX_WIDTH } from './useLiveScreen';
const SCROLL_NOTCHES = 3;

type TapMode = 'click' | 'double' | 'right';
const CONTROL_HINT: Record<TapMode, string> = {
  click: later('You have control. Press the picture to click there'),
  double: later('You have control. Press the picture to double-click there'),
  right: later('You have control. Press the picture to right-click there'),
};
const TAP_MODES: Array<{ value: TapMode; label: string }> = [
  { value: 'click', label: later('Click') },
  { value: 'double', label: later('Double') },
  { value: 'right', label: later('Right') },
];
/** Keys and shortcuts the agent allows in manual control (see tools/keys.py, policy.py). */
const KEYS: Array<{ key: string; label: string }> = [
  { key: 'esc', label: 'Esc' },
  { key: 'tab', label: 'Tab' },
  { key: 'delete', label: 'Del' },
  { key: 'up', label: '↑' },
  { key: 'down', label: '↓' },
  { key: 'left', label: '←' },
  { key: 'right', label: '→' },
];
const HOTKEYS: Array<{ keys: string[]; label: string }> = [
  { keys: ['ctrl', 'c'], label: later('Copy') },
  { keys: ['ctrl', 'v'], label: later('Paste') },
  { keys: ['ctrl', 'z'], label: later('Undo') },
  { keys: ['ctrl', 'a'], label: later('Select all') },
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

  const desktop = useLayout() === 'desktop';
  const height = useControlHeight();

  const { refresh, kick, error: screenError } = useLiveScreen(auto);

  // Every input goes through one queue: moves are merged, clicks keep their
  // order, and the picture refreshes right after each click, key or scroll.
  const kickRef = useRef(kick);
  kickRef.current = kick;
  const queue = useMemo(
    () =>
      new InputQueue(
        (p) => manualInput(p),
        (e, p) => {
          setError(describeError(e));
          // Not to be typed again by hand, unless something new is there already.
          if (p.tool === 'keyboard_type') setText((now) => now || p.args.text);
        },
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

  const scroll = (notches: number) =>
    shot && send({ tool: 'mouse_scroll', args: { ...screenCenter(shot), notches } });
  const typeText = () => {
    // Newlines would act as Enter; the agent rejects them and control chars.
    const clean = text.replace(/[\p{Cc}\p{Zl}\p{Zp}]+/gu, ' ');
    if (!clean) return;
    send({ tool: 'keyboard_type', args: { text: clean } });
    setText('');
  };
  const pressKey = (key: string) => send({ tool: 'keyboard_press', args: { key } });

  const toolbar = (
    <View style={[styles.row, { justifyContent: 'space-between' }]}>
      {inControl ? (
        <Button
          title={t('Give back to AI')}
          variant="secondary"
          busy={busy === 'release'}
          onPress={() => void act('release', releaseControl)}
        />
      ) : (
        <Button
          title={t('Take control')}
          icon="pointer"
          busy={busy === 'take'}
          disabled={!online}
          onPress={() => void act('take', takeControl)}
        />
      )}
      <View style={[styles.row, { gap: 4 }]}>
        <Tap
          title={auto ? t('Live picture is on') : t('Live picture is off')}
          onPress={() => setAuto((a) => !a)}
          look={({ hovered }) => [st.live, { height }, hovered ? { backgroundColor: colors.cardHi } : null]}
        >
          <Dot tone={auto && online ? 'ok' : 'neutral'} size={6} />
          <Text style={[type.secondary, font.medium]}>{auto ? t('Live') : t('Not live')}</Text>
        </Tap>
        <IconButton
          icon="refresh"
          title={t('Refresh')}
          size={height}
          disabled={!online}
          onPress={() => void refresh()}
        />
        <IconButton icon="expand" title={t('Full screen')} size={height} onPress={() => setFull(true)} />
      </View>
    </View>
  );

  const pictureBox = (
    <Pressable
      onPress={PICTURE_MOUSE ? undefined : onTap}
      disabled={!inControl}
      style={[st.picture, inControl ? { borderColor: colors.amber } : null]}
    >
      {/* locationX/Y are relative to this view (the Image fills it exactly). */}
      <View
        ref={picture}
        onLayout={onLayout}
        pointerEvents="box-only"
        style={{ width: '100%', aspectRatio: aspect, backgroundColor: colors.card }}
      >
        {shot ? (
          <Image
            source={{ uri: `data:${shot.mime};base64,${shot.image_base64}` }}
            style={{ width: '100%', height: '100%' }}
            resizeMode="contain"
            fadeDuration={0}
          />
        ) : (
          <View style={[styles.center, { flex: 1 }]}>
            <Text style={type.small}>{online ? t('Loading your PC screen…') : t('Not connected')}</Text>
          </View>
        )}
        {marker && inControl ? <CursorMarker x={marker.x} y={marker.y} /> : null}
      </View>
    </Pressable>
  );

  const caption = (
    <View style={st.caption}>
      <Text style={[type.small, { flexShrink: 1 }]}>
        {inControl
          ? t(CONTROL_HINT[tapMode]) + (lastTap ? ` (${lastTap.x}, ${lastTap.y})` : '')
          : t('View only. Take control to click and type; the AI pauses while you do')}
      </Text>
      {shot ? (
        <Text style={[type.small, { fontVariant: ['tabular-nums'] }]}>
          {t('Monitor {n}', { n: shot.monitor })}, {shot.width} × {shot.height}, {Math.round(shot.scale * 100)}%
        </Text>
      ) : null}
    </View>
  );

  const mouse = (
    <Card style={{ gap: space.md }}>
      <Text style={type.heading}>{t('Mouse')}</Text>
      <View style={{ gap: space.sm }}>
        <Touchpad {...pad} onActive={onTouchpadActive} style={[st.pad, { height: desktop ? 150 : 190 }]}>
          <Text selectable={false} pointerEvents="none" style={[type.small, { textAlign: 'center' }]}>
            {t('Drag to move, tap to click\nTwo fingers: drag to scroll, tap to right-click')}
          </Text>
        </Touchpad>
        <View style={[fromLeft(), { gap: space.sm }]}>
          <Button
            title={t('Left click')}
            variant="secondary"
            style={{ flex: 1, paddingHorizontal: 4 }}
            onPress={() => clickAtCursor('left', 1)}
          />
          <Button
            title={t('Double')}
            variant="secondary"
            style={{ flex: 1, paddingHorizontal: 4 }}
            onPress={() => clickAtCursor('left', 2)}
          />
          <Button
            title={t('Right click')}
            variant="secondary"
            style={{ flex: 1, paddingHorizontal: 4 }}
            onPress={() => clickAtCursor('right', 1)}
          />
        </View>
      </View>
      <View style={{ gap: 6 }}>
        <Text style={type.small}>{desktop ? t('A click on the picture does') : t('A tap on the picture does')}</Text>
        <Segmented
          options={TAP_MODES.map((m) => ({ ...m, label: t(m.label) }))}
          value={tapMode}
          onChange={setTapMode}
        />
      </View>
      <View style={styles.row}>
        <Button
          title={t('Scroll up')}
          variant="secondary"
          style={{ flex: 1 }}
          disabled={!shot}
          onPress={() => scroll(SCROLL_NOTCHES)}
        />
        <Button
          title={t('Scroll down')}
          variant="secondary"
          style={{ flex: 1 }}
          disabled={!shot}
          onPress={() => scroll(-SCROLL_NOTCHES)}
        />
      </View>
    </Card>
  );

  const keyboard = (
    <Card style={{ gap: space.md }}>
      <Text style={type.heading}>{t('Keyboard')}</Text>
      <View style={styles.row}>
        <View style={{ flex: 1 }}>
          <Input
            value={text}
            onChangeText={setText}
            placeholder={t('Text to type on the PC')}
            maxLength={MAX_KEYBOARD_TYPE_LEN}
            onSubmitEditing={typeText}
            blurOnSubmit={false}
          />
        </View>
        <Button title={t('Type')} disabled={!text} onPress={typeText} />
      </View>
      <View style={[st.keys, fromLeft()]}>
        <Key label={t('Enter')} wide onPress={() => pressKey('enter')} />
        <Key label={t('Backspace')} wide onPress={() => pressKey('backspace')} />
        {KEYS.map((k) => (
          <Key key={k.key} label={k.label} onPress={() => pressKey(k.key)} />
        ))}
      </View>
      <View style={st.keys}>
        {HOTKEYS.map((h) => (
          <Key
            key={h.label}
            label={t(h.label)}
            wide
            onPress={() => send({ tool: 'keyboard_hotkey', args: { keys: h.keys } })}
          />
        ))}
      </View>
    </Card>
  );

  return (
    <View style={{ gap: space.md }}>
      {desktop ? (
        <View style={{ flexDirection: 'row', gap: space.xl, alignItems: 'flex-start' }}>
          <View style={{ flex: 1, gap: space.md, minWidth: 0 }}>
            {toolbar}
            {pictureBox}
            {caption}
            <ErrorText>{error ?? screenError}</ErrorText>
          </View>
          {inControl ? (
            <FadeIn style={{ width: 320, gap: space.lg }}>
              {mouse}
              {keyboard}
            </FadeIn>
          ) : null}
        </View>
      ) : (
        <>
          {toolbar}
          {pictureBox}
          {caption}
          {inControl ? mouse : null}
          {/* Below the touchpad, so a message never shifts the pad under a finger. */}
          <ErrorText>{error ?? screenError}</ErrorText>
          {inControl ? keyboard : null}
        </>
      )}
      <FullScreen
        visible={full}
        onClose={() => setFull(false)}
        shot={shot}
        cursor={cursor}
        inControl={inControl}
        handlers={pad}
        onClick={clickAtCursor}
      />
    </View>
  );
}

/** One key, drawn as a keycap. */
function Key({ label, wide, onPress }: { label: string; wide?: boolean; onPress: () => void }) {
  const height = useControlHeight();
  return (
    <Tap
      title={label}
      onPress={onPress}
      look={({ pressed, hovered }) => [
        st.key,
        { height, minWidth: height, paddingHorizontal: wide ? 12 : 8 },
        hovered || pressed ? { backgroundColor: colors.hover } : null,
        pressed ? { borderBottomWidth: 1, marginTop: 1 } : null,
      ]}
    >
      <Text style={[type.small, font.medium, { color: colors.text }]}>{label}</Text>
    </Tap>
  );
}

const st = StyleSheet.create({
  live: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: 10, borderRadius: radius.md },
  picture: { borderRadius: radius.lg, overflow: 'hidden', borderWidth: 1, borderColor: colors.border },
  caption: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', columnGap: space.lg, rowGap: 2 },
  pad: {
    borderRadius: radius.md,
    backgroundColor: colors.bg,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  keys: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  key: {
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.sm,
    borderWidth: 1,
    borderBottomWidth: 2,
    borderColor: colors.border,
    backgroundColor: colors.cardHi,
  },
});
