import { useState, type ReactNode } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';

import type { Approval, Decision } from '../../protocol/types';
import { clockOffset, describeError, respondApproval } from '../../services/session';
import { Button, ErrorText, styles } from '../../ui/components';
import { Icon } from '../../ui/Icon';
import { colors, font, radius, space, type } from '../../ui/theme';
import { secondsLeft, useNow } from '../../util/useNow';
import { atStart, said, t } from '../../i18n/language';

/** Keeps the buttons in sight while the clock runs. */
const MAX_PREVIEW = 150;

/** "Let JARVIS work in Calculator for this task?" */
function question({ kind, name, opens }: NonNullable<Approval['scope']>): string {
  if (opens) return t('Let JARVIS open {name} and work in it for this task?', { name });
  if (kind === 'website') return t('Let JARVIS work on {name} for this task?', { name });
  return t('Let JARVIS work in {name} for this task?', { name });
}

/**
 * Asks once for an app or website, or shows exactly what one step will do (tool + full args).
 */
export function ApprovalCard({ approval }: { approval: Approval }) {
  const now = useNow(1000);
  const left = secondsLeft(approval.expires_at, now + clockOffset());
  const expired = left <= 0;
  const [busy, setBusy] = useState<Decision | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [width, setWidth] = useState(0);
  const { scope } = approval;
  const [details, setDetails] = useState(false);

  const respond = async (decision: Decision) => {
    setBusy(decision);
    setError(null);
    try {
      await respondApproval(approval.approval_id, approval.task_id, decision, approval.step_hash);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(null);
    }
  };

  // The PC names the setting behind a rule; that is for its owner's settings file.
  const reason = said(approval.reason.replace(/\s*\(JARVIS_\w+=\w+\)/, '')).replace(/^./, (c) => c.toUpperCase());
  // Wrapped, never cut off. Line breaks inside a value are escaped, so only the layout changes.
  const sent = JSON.stringify(approval.args, null, 1).replace(/\n\s*/g, ' ');
  const p = approval.preview;
  // The picture shrinks to the card, and the circle with it.
  const scale = p && width > 0 ? Math.min(1, width / p.width, MAX_PREVIEW / p.height) : 1;

  const exact = !scope || details;
  const button = (title: string, decision: Decision, variant: 'primary' | 'secondary' | 'danger') => (
    <Button
      title={title}
      variant={variant}
      style={scope && decision === 'approve_task' ? undefined : { flex: 1 }}
      busy={busy === decision}
      disabled={busy !== null || expired}
      onPress={() => void respond(decision)}
    />
  );

  return (
    <View style={st.card}>
      <View style={st.head}>
        <Icon name="question" size={16} color={colors.amber} />
        <Text style={[type.small, font.medium, { flex: 1, color: colors.amber }]}>{t('Approval needed')}</Text>
        <Text style={[type.small, st.time, expired ? { color: colors.redText } : null]}>
          {expired ? t('Expired') : `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`}
        </Text>
      </View>

      <View style={{ padding: space.lg, gap: space.md }}>
        <View style={{ gap: space.xs }}>
          <Text style={[type.body, font.medium, atStart()]}>
            {scope ? question(scope) : said(approval.description)}
          </Text>
          {scope ? (
            <>
              <Text style={type.secondary}>{t('First: {step}', { step: said(approval.description) })}</Text>
              <Text style={type.secondary}>{t('It still asks before it sends, deletes or pays for something.')}</Text>
            </>
          ) : reason ? (
            <Text style={type.secondary}>{reason}</Text>
          ) : null}
        </View>

        {p && exact ? (
          <View style={{ gap: 6 }} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
            <View style={[st.preview, { width: p.width * scale, height: p.height * scale }]}>
              <Image
                accessibilityLabel={t('Screen around the click point')}
                source={{ uri: `data:${p.mime};base64,${p.image_base64}` }}
                style={{ width: '100%', height: '100%' }}
                resizeMode="contain"
              />
              <View pointerEvents="none" style={[st.point, { left: p.point_x * scale - 12, top: p.point_y * scale - 12 }]} />
            </View>
            <Text style={type.small}>{t('The red circle is where JARVIS will click')}</Text>
          </View>
        ) : null}

        {approval.target_window && exact ? (
          <Fact label={t('Window')}>
            <Text style={[type.secondary, { color: colors.text }, atStart()]}>
              {approval.target_window.title ?? t('(untitled)')} ({approval.target_window.process})
            </Text>
          </Fact>
        ) : null}
        {exact ? (
          <Fact label={t('Exactly what will be sent')}>
            <View style={st.code}>
              <Text selectable style={type.mono}>
                <Text style={{ color: colors.text }}>{approval.tool}</Text> {sent}
              </Text>
            </View>
          </Fact>
        ) : null}
        <ErrorText>{error}</ErrorText>
        {scope ? (
          <View style={{ gap: space.sm }}>
            {button(t('OK'), 'approve_task', 'primary')}
            <View style={styles.row}>
              {button(t('No'), 'reject', 'secondary')}
              {button(t('Only this step'), 'approve', 'secondary')}
            </View>
            <Button
              small
              title={details ? t('Hide details') : t('Show details')}
              variant="ghost"
              onPress={() => setDetails(!details)}
            />
          </View>
        ) : (
          <View style={styles.row}>
            {button(t('Reject'), 'reject', 'danger')}
            {button(t('Approve'), 'approve', 'primary')}
          </View>
        )}
      </View>
    </View>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <View style={{ gap: space.xs }}>
      <Text style={type.small}>{label}</Text>
      {children}
    </View>
  );
}

const st = StyleSheet.create({
  card: {
    backgroundColor: colors.card,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: 'rgba(232, 180, 90, 0.4)',
    overflow: 'hidden',
  },
  head: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: 40,
    paddingHorizontal: space.lg,
    backgroundColor: colors.amberSoft,
  },
  time: { ...font.medium, color: colors.amber, fontVariant: ['tabular-nums'] },
  preview: { borderRadius: radius.sm, borderWidth: 1, borderColor: colors.border, overflow: 'hidden' },
  point: { position: 'absolute', width: 24, height: 24, borderRadius: 12, borderWidth: 3, borderColor: colors.red },
  code: { padding: 10, borderRadius: radius.sm, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.bg },
});
