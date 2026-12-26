import { useEffect, useMemo, useRef, useState, type ComponentRef } from 'react';
import {
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  type GestureResponderEvent,
  type LayoutChangeEvent,
} from 'react-native';

import type { ManualInputPayload } from '../../protocol/types';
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
import { KeyPad, Shortcuts, TypeLine } from './KeyPads';
import { usePcKeys } from './pcKeys';
import { PcPicture } from './PcPicture';
import { PICTURE_MOUSE, usePictureMouse } from './pictureMouse';
import { useHandedAway } from '../handover';
import { Touchpad, type TouchpadHandlers } from './Touchpad';
import { useLiveScreen } from './useLiveScreen';
import { fromLeft, t } from '../../i18n/language';

export { REFRESH_MS, SCREEN_MAX_WIDTH } from './useLiveScreen';
const SCROLL_NOTCHES = 3;

/**
 * The PC's screen, live while this page is in front, plus manual control while the human owns
 * control. On a phone the picture stays at the top and only what is below it moves.
 */
export function ScreenPanel() {
  const shot = useAppState((s) => s.screenshot);
  const owner = useAppState((s) => s.controlOwner);
  const online = useAppState((s) => s.connection === 'online');
  const allKeys = useAppState((s) => s.status?.all_keys === true);
  const [layout, setLayout] = useState({ viewWidth: 0, viewHeight: 0 });
  const [auto, setAuto] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [lastTap, setLastTap] = useState<{ x: number; y: number } | null>(null);
  const [writing, setWriting] = useState(false);
  /** While a finger is on the touchpad, the page must not scroll under it. */
  const [padActive, setPadActive] = useState(false);
  const [room, setRoom] = useState(0);
  const [full, setFull] = useState(false);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const cursorRef = useRef<{ x: number; y: number } | null>(null);
  const scrollRest = useRef(0);
  const shotRef = useRef(shot);
  shotRef.current = shot;
  const away = useHandedAway();
  const inControl = owner === 'human' && away === null;

  const desktop = useLayout() === 'desktop';
  const height = useControlHeight();

  const { refresh, kick, error: screenError } = useLiveScreen(auto && away === null);

  // Every input goes through one queue: moves are merged, clicks keep their
  // order, and the picture refreshes right after each click, key or scroll.
  const keysRef = useRef<ReturnType<typeof usePcKeys> | null>(null);
  const kickRef = useRef(kick);
  kickRef.current = kick;
  const queue = useMemo(
    () =>
      new InputQueue(
        (p) => manualInput(p),
        (e, p) => {
          setError(describeError(e));
          if (p.tool === 'keyboard_type') keysRef.current?.giveBack(p.args.text);
        },
        (p) => {
          if (p.tool !== 'mouse_move') kickRef.current(p.tool === 'mouse_scroll' ? 0 : 150);
        },
      ),
    [],
  );
  useEffect(() => {
    if (!inControl) queue.clear();
    if (!inControl) keysRef.current?.release();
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
  const keys = usePcKeys(send);
  keysRef.current = keys;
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
        button: right ? 'right' : 'left',
        count: 1,
      },
    });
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

  const scroll = (notches: number) => {
    const pt = currentCursor();
    if (pt) send({ tool: 'mouse_scroll', args: { ...pt, notches } });
  };

  // Never more than about half of the page, or there is no place for the buttons under it.
  const fits = !desktop && room > 0 ? { width: '100%' as const, maxWidth: room * 0.5 * aspect, alignSelf: 'center' as const } : null;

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
          disabled={!online || away !== null}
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
        {inControl ? (
          <IconButton
            icon="keyboard"
            title={writing ? t('Hide the keyboard') : t('Keyboard')}
            size={height}
            onPress={() => setWriting((w) => !w)}
          />
        ) : (
          <IconButton
            icon="refresh"
            title={t('Refresh')}
            size={height}
            disabled={!online}
            onPress={() => void refresh()}
          />
        )}
        <IconButton icon="expand" title={t('Full screen')} size={height} onPress={() => setFull(true)} />
      </View>
    </View>
  );

  const pictureBox = (
    <Pressable
      onPress={PICTURE_MOUSE ? undefined : onTap}
      disabled={!inControl}
      style={[st.picture, inControl ? { borderColor: colors.amber } : null, fits]}
    >
      {/* locationX/Y are relative to this view (the Image fills it exactly). */}
      <View
        ref={picture}
        onLayout={onLayout}
        pointerEvents="box-only"
        style={{ width: '100%', aspectRatio: aspect, backgroundColor: colors.card }}
      >
        {shot ? (
          <PcPicture shot={shot} style={{ width: '100%', height: '100%' }} />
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
          ? t('You have control. Press the picture to click there')
          : t('View only. Take control to click and type; the AI pauses while you do')}
      </Text>
      {shot ? (
        <Text style={[type.small, { fontVariant: ['tabular-nums'] }]}>
          {t('Monitor {n}', { n: shot.monitor })}, {shot.width} × {shot.height}, {Math.round(shot.scale * 100)}%
        </Text>
      ) : null}
    </View>
  );

  // A phone held sideways: the buttons first, the touchpad below them.
  const low = !desktop && room > 0 && room < 400;
  // The touchpad takes the room that is left, and the buttons stay near the thumb.
  const mouse = (
    <View style={[{ gap: space.sm }, desktop ? null : { flexGrow: 1 }, low ? { flexDirection: 'column-reverse' } : null]}>
      <Touchpad {...pad} onActive={setPadActive} style={[st.pad, desktop ? { height: 150 } : { minHeight: 170, maxHeight: 360, flexGrow: 1 }]}>
        <Text selectable={false} pointerEvents="none" style={[type.small, { textAlign: 'center' }]}>
          {t('Drag to move, tap to click\nTwo fingers: drag to scroll, tap to right-click')}
        </Text>
      </Touchpad>
      <View style={[fromLeft(), { gap: space.sm, flexWrap: 'wrap' }]}>
        <MouseButton title={t('Left click')} onPress={() => clickAtCursor('left', 1)} />
        <MouseButton title={t('Double click')} onPress={() => clickAtCursor('left', 2)} />
        <MouseButton title={t('Right click')} onPress={() => clickAtCursor('right', 1)} />
      </View>
      <View style={[fromLeft(), { gap: space.sm, flexWrap: 'wrap' }]}>
        <MouseButton title={t('Scroll up')} onPress={() => scroll(SCROLL_NOTCHES)} />
        <MouseButton title={t('Scroll down')} onPress={() => scroll(-SCROLL_NOTCHES)} />
      </View>
    </View>
  );
  const typing = inControl && writing;
  // The notice above says who has the PC; an old picture here would only mislead.
  if (away !== null) return null;
  const problem = <ErrorText>{error ?? screenError}</ErrorText>;

  return (
    <View style={desktop ? null : { flex: 1, minHeight: 0 }} onLayout={(e) => setRoom(e.nativeEvent.layout.height)}>
      {desktop ? (
        <View style={{ flexDirection: 'row', gap: space.xl, alignItems: 'flex-start' }}>
          <View style={{ flex: 1, gap: space.md, minWidth: 0 }}>
            {toolbar}
            {pictureBox}
            {caption}
            {problem}
          </View>
          {inControl ? (
            <FadeIn style={{ width: 320, gap: space.lg }}>
              <Card>{mouse}</Card>
              {typing ? (
                <Card style={{ gap: space.md }}>
                  <TypeLine keys={keys} autoFocus />
                  <KeyPad keys={keys} all={allKeys} />
                  <Shortcuts keys={keys} all={allKeys} />
                </Card>
              ) : null}
            </FadeIn>
          ) : null}
        </View>
      ) : (
        <>
          <View style={{ gap: space.md }}>
            {toolbar}
            {pictureBox}
            {/* Right below the picture: both stay in sight above the phone's keyboard. */}
            {typing ? <TypeLine keys={keys} autoFocus /> : null}
          </View>
          <ScrollView
            style={{ flex: 1, minHeight: 0 }}
            contentContainerStyle={{ flexGrow: 1, gap: space.md, paddingVertical: space.md }}
            keyboardShouldPersistTaps="handled"
            scrollEnabled={!padActive}
          >
            {typing ? <KeyPad keys={keys} all={allKeys} oneRow /> : null}
            {typing ? <Shortcuts keys={keys} all={allKeys} oneRow /> : null}
            {inControl ? mouse : null}
            {/* Below the touchpad, so a message never shifts the pad under a finger. */}
            {problem}
            {caption}
          </ScrollView>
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
        keys={keys}
        allKeys={allKeys}
      />
    </View>
  );
}

function MouseButton({ title, onPress }: { title: string; onPress: () => void }) {
  return <Button title={title} variant="secondary" style={{ flexGrow: 1, paddingHorizontal: space.sm }} onPress={onPress} />;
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
});
