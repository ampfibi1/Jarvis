import { useEffect, useState } from 'react';
import { Modal, Pressable, StyleSheet, Text, View } from 'react-native';

import { Button } from './components';
import { setDialogHost, type Dialog } from './dialog';
import { FadeIn } from './FadeIn';
import { colors, radius, space, type } from './theme';
import { t } from '../i18n/language';

/** Shows what dialog.ts is asked to; once in the app, above everything. */
export function DialogHost() {
  const [queue, setQueue] = useState<Dialog[]>([]);
  useEffect(() => {
    setDialogHost((d) => setQueue((q) => [...q, d]));
    return () => setDialogHost(null);
  }, []);
  const d = queue[0];
  const close = () => setQueue((q) => q.slice(1));
  if (!d) return null;
  return (
    <Modal transparent visible animationType="none" onRequestClose={close} statusBarTranslucent>
      <View style={st.back}>
        <Pressable accessibilityLabel={t('Close')} style={StyleSheet.absoluteFill} onPress={close} />
        <FadeIn style={st.box}>
          <View accessibilityRole="alert" style={{ gap: space.sm }}>
            <Text style={[type.heading, { fontSize: 17, lineHeight: 24 }]}>{d.title}</Text>
            <Text style={type.secondary}>{d.message}</Text>
          </View>
          <View style={st.actions}>
            {d.action ? <Button title={t('Cancel')} variant="secondary" onPress={close} /> : null}
            <Button
              title={d.action ?? t('OK')}
              variant={d.action ? 'danger' : 'primary'}
              onPress={() => {
                close();
                d.onYes?.();
              }}
            />
          </View>
        </FadeIn>
      </View>
    </Modal>
  );
}

const st = StyleSheet.create({
  back: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: space.xl,
    backgroundColor: 'rgba(4, 5, 6, 0.66)',
  },
  box: {
    width: '100%',
    maxWidth: 420,
    gap: space.xl,
    padding: space.xl,
    borderRadius: radius.xl,
    borderWidth: 1,
    borderColor: colors.borderHi,
    backgroundColor: colors.card,
  },
  actions: { flexDirection: 'row', justifyContent: 'flex-end', gap: space.sm },
});
