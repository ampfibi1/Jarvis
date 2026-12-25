import { useRef, useState } from 'react';
import { Image, View, type StyleProp, type ViewStyle } from 'react-native';

import { fit, pictureUri, type Part, type Shot } from './picture';

interface Shown {
  whole: string;
  over: Part | null;
}

/**
 * The PC's screen. A new picture lies over the old one until the phone has unpacked it,
 * so nothing flickers. That one is finished before the newest is begun: on a slow phone
 * they would otherwise push each other out, and none would ever be seen.
 */
export function PcPicture({ shot, style }: { shot: Shot; style?: StyleProp<ViewStyle> }) {
  const newest: Shown = { whole: pictureUri(shot), over: shot.over ?? null };
  const [ready, setReady] = useState<Shown>(newest);
  const [coming, setComing] = useState<Shown | null>(null);
  const unpacked = useRef(new Set<string>());
  const [box, setBox] = useState<{ w: number; h: number } | null>(null);
  const place = box && fit(box, shot);
  const next = coming ?? newest;
  const newWhole = next.whole !== ready.whole;
  const newOver = next.over !== null && (newWhole || next.over.uri !== ready.over?.uri);
  if (coming === null && (newWhole || newOver)) setComing(newest);

  /** Also when it cannot be unpacked: then the next one has to come. */
  const done = (uri: string) => {
    unpacked.current.add(uri);
    if (newWhole && !unpacked.current.has(next.whole)) return;
    if (newOver && next.over && !unpacked.current.has(next.over.uri)) return;
    unpacked.current.clear();
    setReady(next);
    setComing(null);
  };

  const part = (p: Part, isNew = false) => (
    <Image
      key={p.uri}
      source={{ uri: p.uri }}
      onLoad={isNew ? () => done(p.uri) : undefined}
      onError={isNew ? () => done(p.uri) : undefined}
      fadeDuration={0}
      style={{
        position: 'absolute',
        left: `${(p.left / shot.width) * 100}%`,
        top: `${(p.top / shot.height) * 100}%`,
        width: `${(p.width / shot.width) * 100}%`,
        height: `${(p.height / shot.height) * 100}%`,
      }}
    />
  );
  const whole = (at: string, isNew = false) => (
    <Image
      key={at}
      source={{ uri: at }}
      onLoad={isNew ? () => done(at) : undefined}
      onError={isNew ? () => done(at) : undefined}
      fadeDuration={0}
      style={{ position: 'absolute', left: 0, top: 0, width: '100%', height: '100%' }}
    />
  );
  return (
    <View
      style={[{ overflow: 'hidden' }, style]}
      onLayout={(e) => setBox({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
    >
      {place ? (
        <View pointerEvents="none" style={{ position: 'absolute', ...place }}>
          {whole(ready.whole)}
          {ready.over ? part(ready.over) : null}
          {newWhole ? whole(next.whole, true) : null}
          {newOver && next.over ? part(next.over, true) : null}
        </View>
      ) : null}
    </View>
  );
}
