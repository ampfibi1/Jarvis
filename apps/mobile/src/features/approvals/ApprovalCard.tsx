import { useState } from 'react';
import { Image, ScrollView, Text, View } from 'react-native';

import type { Approval } from '../../protocol/types';
import { clockOffset, describeError, respondApproval } from '../../services/session';
import { Button, Card, ErrorText, Label, Muted, styles } from '../../ui/components';
import { colors } from '../../ui/theme';
import { secondsLeft, useNow } from '../../util/useNow';

/** Shows exactly what will run (tool + full args) and asks Approve / Reject. */
export function ApprovalCard({ approval }: { approval: Approval }) {
  const now = useNow(1000);
  const left = secondsLeft(approval.expires_at, now + clockOffset());
  const expired = left <= 0;
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const respond = async (decision: 'approve' | 'reject') => {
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

  return (
    <Card style={{ borderColor: colors.amber, borderWidth: 2 }}>
      <View style={[styles.row, { justifyContent: 'space-between' }]}>
        <Label>Approval needed</Label>
        <Text style={{ color: expired ? colors.redText : colors.amber, fontWeight: '700' }}>
          {expired ? 'expired' : `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`}
        </Text>
      </View>
      <Text style={styles.text}>{approval.description}</Text>
      {approval.reason ? <Muted>Why: {approval.reason}</Muted> : null}
      {approval.target_window ? (
        <Muted>
          Target window: {approval.target_window.title ?? '(untitled)'} ·{' '}
          {approval.target_window.process}
        </Muted>
      ) : null}
      {approval.preview ? (
        <View style={{ alignSelf: 'center', marginVertical: 6 }}>
          <Image
            accessibilityLabel="Screen around the click point"
            source={{ uri: `data:${approval.preview.mime};base64,${approval.preview.image_base64}` }}
            style={{ width: approval.preview.width, height: approval.preview.height }}
            resizeMode="contain"
          />
          <View
            pointerEvents="none"
            style={{
              position: 'absolute',
              left: approval.preview.point_x - 10,
              top: approval.preview.point_y - 10,
              width: 20,
              height: 20,
              borderRadius: 10,
              borderWidth: 3,
              borderColor: colors.red,
            }}
          />
          <Muted>The red circle is where JARVIS will click.</Muted>
        </View>
      ) : null}
      <Muted>Tool</Muted>
      <Text style={[styles.text, { fontFamily: 'monospace' }]}>{approval.tool}</Text>
      <Muted>Arguments (exactly what will be sent)</Muted>
      <ScrollView horizontal style={{ backgroundColor: colors.bg, borderRadius: 8, padding: 8 }}>
        <Text selectable style={{ color: colors.text, fontFamily: 'monospace', fontSize: 13 }}>
          {JSON.stringify(approval.args, null, 2)}
        </Text>
      </ScrollView>
      <ErrorText>{error}</ErrorText>
      <View style={styles.row}>
        <Button
          title="Reject"
          variant="danger"
          style={{ flex: 1 }}
          busy={busy === 'reject'}
          disabled={busy !== null || expired}
          onPress={() => void respond('reject')}
        />
        <Button
          title="Approve"
          variant="success"
          style={{ flex: 1 }}
          busy={busy === 'approve'}
          disabled={busy !== null || expired}
          onPress={() => void respond('approve')}
        />
      </View>
    </Card>
  );
}
