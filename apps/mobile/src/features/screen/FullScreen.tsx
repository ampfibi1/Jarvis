import { useState } from 'react';
import { Dimensions, Modal, StatusBar, Text, View, type LayoutChangeEvent } from 'react-native';

import { Glass } from '../../ui/Glass';
import { Icon, type IconName } from '../../ui/Icon';
import { Tap } from '../../ui/Tap';
import { colors, font, radius, type } from '../../ui/theme';
import { screenToView } from './coords';
import { PcPicture } from './PcPicture';
import type { Shot } from './picture';
import { KeyPad, Shortcuts, TypeLine } from './KeyPads';
import type { PcKeys } from './pcKeys';
import { Touchpad, type TouchpadHandlers } from './Touchpad';
import { useSeenHeight } from '../../ui/fitAboveKeyboard';
import { KeyboardRoom } from '../../ui/KeyboardRoom';
import { fromLeft, t } from '../../i18n/language';

/** Turns a drag on the phone into a drag on the picture when it is rotated 90° clockwise. */
export function unrotate(dx: number, dy: number, rotated: boolean): { dx: number; dy: number } {
  return rotated ? { dx: dy, dy: -dx } : { dx, dy };
}

/** Floats above the picture, so it is glass. With an icon the label is only its name. */
function Chip({ label, icon, onPress }: { label: string; icon?: IconName; onPress: () => void }) {
  return (
    <Tap
      title={label}
      onPress={onPress}
      hitSlop={6}
      look={({ pressed, hovered }) => ({ opacity: pressed ? 0.6 : hovered ? 0.85 : 1 })}
    >
      <Glass
        interactive
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          gap: 6,
          minHeight: 44,
          justifyContent: 'center',
          minWidth: 44,
          paddingHorizontal: icon ? 0 : 14,
          borderRadius: radius.md,
          overflow: 'hidden',
        }}
      >
        {icon ? (
          <Icon name={icon} color={colors.text} />
        ) : (
          <Text style={[type.secondary, font.medium, { color: colors.text }]}>{label}</Text>
        )}
      </Glass>
    </Tap>
  );
}

/**
 * The PC screen alone, filling the phone. Still live. While you have control the
 * whole picture works as a touchpad (drag, tap, two-finger tap and scroll).
 */
export function FullScreen({
  visible,
  onClose,
  shot,
  cursor,
  inControl,
  handlers,
  onClick,
  keys,
  allKeys,
}: {
  visible: boolean;
  onClose: () => void;
  shot: Shot | null;
  cursor: { x: number; y: number } | null;
  inControl: boolean;
  handlers: TouchpadHandlers;
  onClick: (button: 'left' | 'right', count: 1 | 2) => void;
  keys: PcKeys;
  allKeys: boolean;
}) {
  // A phone held upright shows the PC sideways; a wide screen already fits it.
  const [turned, setTurned] = useState(() => {
    const w = Dimensions.get('window');
    return w.height > w.width;
  });
  const [writing, setWriting] = useState(false);
  const typing = writing && inControl;
  const rotated = turned && !typing; // the phone's keyboard stands upright, so the picture does too
  const seen = useSeenHeight();
  const [area, setArea] = useState({ w: 0, h: 0 });
  const onLayout = (e: LayoutChangeEvent) =>
    setArea({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height });

  // Rotated: a box with swapped sides, turned 90° about its centre.
  const boxW = rotated ? area.h : area.w;
  const boxH = rotated ? area.w : area.h;
  const marker =
    shot && cursor && boxW > 0
      ? screenToView(cursor, shot, { viewWidth: boxW, viewHeight: boxH })
      : null;

  const padHandlers: TouchpadHandlers = {
    onMove: (dx, dy) => {
      const r = unrotate(dx, dy, rotated);
      handlers.onMove(r.dx, r.dy, boxW);
    },
    onScroll: (dx, dy) => {
      const r = unrotate(dx, dy, rotated);
      handlers.onScroll(r.dx, r.dy);
    },
    onTap: handlers.onTap,
  };

  return (
    <Modal visible={visible} animationType="fade" onRequestClose={onClose} statusBarTranslucent>
      <StatusBar hidden={visible} />
      <KeyboardRoom style={[{ backgroundColor: '#000' }, seen === undefined ? { flex: 1 } : { height: seen }]}>
      <View style={{ flex: 1, minHeight: 0 }} onLayout={onLayout}>
        {boxW > 0 ? (
          <Touchpad
            {...padHandlers}
            disabled={!inControl}
            style={{
              position: 'absolute',
              width: boxW,
              height: boxH,
              left: (area.w - boxW) / 2,
              top: (area.h - boxH) / 2,
              transform: rotated ? [{ rotate: '90deg' }] : [],
            }}
          >
            {shot ? (
              <PcPicture shot={shot} style={{ width: '100%', height: '100%' }} />
            ) : null}
            {marker && inControl ? <CursorMarker x={marker.x} y={marker.y} /> : null}
          </Touchpad>
        ) : null}
        <View
          style={{
            position: 'absolute',
            top: 36,
            right: 12,
            ...fromLeft(),
            gap: 8,
            flexWrap: 'wrap',
            justifyContent: 'flex-end',
          }}
          pointerEvents="box-none"
        >
          {inControl ? (
            <>
              <Chip label={t('Left')} onPress={() => onClick('left', 1)} />
              <Chip label={t('Double')} onPress={() => onClick('left', 2)} />
              <Chip label={t('Right')} onPress={() => onClick('right', 1)} />
              <Chip
                label={typing ? t('Hide the keyboard') : t('Keyboard')}
                icon="keyboard"
                onPress={() => setWriting((w) => !w)}
              />
            </>
          ) : null}
          <Chip label={t('Rotate')} icon="rotate" onPress={() => setTurned((r) => !r)} />
          <Chip label={t('Close')} icon="close" onPress={onClose} />
        </View>
      </View>
      {typing ? (
        <View style={{ gap: 8, padding: 10, backgroundColor: colors.bg }}>
          <TypeLine keys={keys} autoFocus />
          <KeyPad keys={keys} all={allKeys} oneRow />
          <Shortcuts keys={keys} all={allKeys} oneRow />
        </View>
      ) : null}
      </KeyboardRoom>
    </Modal>
  );
}

/** A small arrow-like dot showing where JARVIS last put the PC's cursor. */
export function CursorMarker({ x, y }: { x: number; y: number }) {
  return (
    <View
      pointerEvents="none"
      style={{
        position: 'absolute',
        left: x - 7,
        top: y - 7,
        width: 14,
        height: 14,
        borderRadius: 7,
        borderWidth: 2,
        borderColor: '#fff',
        backgroundColor: colors.amber,
        shadowColor: '#000',
        shadowOpacity: 0.6,
        shadowRadius: 2,
        elevation: 3,
      }}
    />
  );
}
