import { useState } from 'react';
import { View } from 'react-native';

import { MAX_ROUTINE_NAME, type Task } from '../../protocol/types';
import { describeError, saveRoutine } from '../../services/session';
import { useAppState } from '../../state/store';
import { Button, ErrorText, Input, Muted, styles } from '../../ui/components';
import { t } from '../../i18n/language';

/** Keeps a finished task under a name. Shown only when the PC says it can be repeated. */
export function SaveRoutine({ task }: { task: Task }) {
  const known = useAppState((s) => s.routines);
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (saved) return <Muted>{t('Saved. Say "{name}" or tap it to do this again.', { name: saved })}</Muted>;
  if (!task.can_save) return null;
  if (!naming) {
    return (
      <View style={{ alignItems: 'flex-start' }}>
        <Button title={t('Save as routine')} icon="save" variant="secondary" small onPress={() => setNaming(true)} />
      </View>
    );
  }

  const wanted = name.trim();
  const replaces = known.some((r) => r.name.toLowerCase() === wanted.toLowerCase());

  const save = async () => {
    if (wanted.length < 2 || busy) return;
    setBusy(true);
    setError(null);
    try {
      await saveRoutine(task.task_id, wanted);
      setSaved(wanted);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: 8 }}>
      <Input
        value={name}
        onChangeText={setName}
        placeholder={t('Name, for example Morning start')}
        accessibilityLabel={t('Name of the routine')}
        maxLength={MAX_ROUTINE_NAME}
        autoFocus
        onSubmitEditing={() => void save()}
      />
      {replaces ? <Muted>{t('This replaces the routine with the same name.')}</Muted> : null}
      <View style={styles.row}>
        <Button title={t('Save')} busy={busy} disabled={wanted.length < 2} onPress={() => void save()} />
        <Button title={t('Not now')} variant="ghost" onPress={() => setNaming(false)} />
      </View>
      <ErrorText>{error}</ErrorText>
    </View>
  );
}
