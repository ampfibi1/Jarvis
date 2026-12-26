import { Switch } from 'react-native';

import { Row, Section } from '../../ui/components';
import { colors } from '../../ui/theme';
import { t } from '../../i18n/language';
import { earsThere } from './ears';
import { changeTalkSettings, useTalkSettings, type TalkSettings } from './talkSettings';

/** Settings: how JARVIS listens on this device. */
export function TalkSection() {
  const now = useTalkSettings();
  const there = earsThere();
  const toggle = (name: keyof TalkSettings, label: string, disabled = false) => (
    <Switch
      accessibilityLabel={label}
      value={now[name] && !disabled}
      disabled={disabled}
      onValueChange={(on) => void changeTalkSettings({ [name]: on }).catch(() => undefined)}
      trackColor={{ true: colors.accent, false: colors.hover }}
      thumbColor={colors.primary}
    />
  );
  return (
    <Section title={t('Talking')}>
      <Row
        first
        label={t('Show my words while I speak')}
        detail={
          there
            ? t(
                'Your phone writes them down, in one language at a time. Turn this off if you mix languages; the AI on the PC then does it after you have spoken.',
              )
            : t('This browser cannot do that. Chrome and Safari can.')
        }
      >
        {toggle('live', t('Show my words while I speak'), !there)}
      </Row>
      <Row
        label={t('Interrupt by talking')}
        detail={t('Talk while JARVIS works or speaks, and it stops and listens. Tapping the talk button always does that.')}
      >
        {toggle('interrupt', t('Interrupt by talking'), !there || !now.live)}
      </Row>
    </Section>
  );
}
