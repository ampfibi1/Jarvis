import { Text, View } from 'react-native';

import { type Chosen, LANGUAGES, setLanguage, t, useLanguage } from '../i18n/language';
import { describeError } from '../services/session';
import { styles } from './components';
import { notify } from './dialog';
import { Icon } from './Icon';
import { Tap } from './Tap';
import { colors, font, type } from './theme';

const choose = (language: Chosen | null) =>
  void setLanguage(language).catch((e) => notify(t('The language could not be saved'), describeError(e)));

const NAMES = Object.entries(LANGUAGES) as Array<[Chosen, string]>;

/** One line for each language, in its own words. */
export function LanguageRows() {
  const now = useLanguage();
  const rows: Array<[Chosen | null, string]> = [[null, t('Automatic')], ...NAMES];
  return rows.map(([language, name], i) => (
    <Tap
      key={name}
      title={name}
      role="radio"
      selected={now === language}
      onPress={() => choose(language)}
      look={({ hovered, pressed }) => [
        styles.line,
        i ? styles.lineBorder : null,
        hovered || pressed ? { backgroundColor: colors.cardHi } : null,
      ]}
    >
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[type.secondary, { alignSelf: 'flex-start', color: colors.text }]}>{name}</Text>
        {language ? null : <Text style={type.small}>{t('Talk in any language; the app is in English')}</Text>}
      </View>
      {now === language ? <Icon name="check" color={colors.accent} /> : null}
    </Tap>
  ));
}

/** The same in one line, before this device is paired. */
export function LanguageLine() {
  const now = useLanguage() ?? 'en';
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 4 }}>
      {NAMES.map(([language, name]) => (
        <Tap
          key={language}
          title={name}
          role="radio"
          selected={now === language}
          onPress={() => choose(language)}
          look={({ hovered }) => [
            { minHeight: 36, paddingHorizontal: 10, borderRadius: 9, justifyContent: 'center' },
            hovered ? { backgroundColor: colors.cardHi } : null,
          ]}
        >
          <Text style={[type.small, now === language ? { ...font.medium, color: colors.text } : null]}>{name}</Text>
        </Tap>
      ))}
    </View>
  );
}
