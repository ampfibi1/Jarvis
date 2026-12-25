import { useState } from 'react';
import { Image, View, type StyleProp, type ViewStyle } from 'react-native';

import { fit, pictureUri, type Part, type Shot } from './picture';

interface Shown {
  whole: string;
  over: Part | null;
}

/**
 * The PC's screen. A new picture lies over the old one until the phone has unpacked it,
 * so nothing flickers, however fast they come.
 */
export function PcPicture({ shot, style }: { shot: Shot; style?: StyleProp<ViewStyle> }) {
  const next: Shown = { whole: pictureUri(shot), over: shot.over ?? null };
  const [ready, setReady] = useState<Shown>(next);
  const [box, setBox] = useState<{ w: number; h: number } | null>(null);
  const place = box && fit(box, shot);

  const part = (p: Part, done?: () => void) => (
    <Image
      key={p.uri}
      source={{ uri: p.uri }}
      onLoad={done}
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
  const whole = (at: string, done?: () => void) => (
    <Image
      key={at}
      source={{ uri: at }}
      onLoad={done}
      fadeDuration={0}
      style={{ position: 'absolute', left: 0, top: 0, width: '100%', height: '100%' }}
    />
  );
  const newWhole = next.whole !== ready.whole;
  const newOver = next.over !== null && next.over.uri !== ready.over?.uri;
  const done = () => setReady(next);
  return (
    <View
      style={[{ overflow: 'hidden' }, style]}
      onLayout={(e) => setBox({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
    >
      {place ? (
        <View pointerEvents="none" style={{ position: 'absolute', ...place }}>
          {whole(ready.whole)}
          {ready.over ? part(ready.over) : null}
          {newWhole ? whole(next.whole, newOver ? undefined : done) : null}
          {newOver && next.over ? part(next.over, done) : null}
        </View>
      ) : null}
    </View>
  );
}
