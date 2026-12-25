import { usePathname, useRouter } from 'expo-router';
import { useContext, useState, type ReactNode } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaInsetsContext } from 'react-native-safe-area-context';

import { describeError, runRoutine } from '../services/session';
import { useAppState } from '../state/store';
import { Button, Dot, IconButton } from './components';
import { notify } from './dialog';
import { Icon, Mark, type IconName } from './Icon';
import { resumeAgent, useAgentState } from './StatusHero';
import { StopButton } from './StopButton';
import { Tap } from './Tap';
import { colors, font, radius, space, type } from './theme';
import { useLayout } from './useLayout';
import { atStart, later, t, useLanguage } from '../i18n/language';

export type Place = '/home' | '/screen' | '/history' | '/settings';
const PLACES: ReadonlyArray<{ to: Place; label: string; icon: IconName; also?: string }> = [
  { to: '/home', label: later('Assistant'), icon: 'chat' },
  { to: '/screen', label: later('PC screen'), icon: 'monitor' },
  { to: '/history', label: later('History'), icon: 'history', also: '/task/' },
  { to: '/settings', label: later('Settings'), icon: 'settings' },
];

const NO_INSETS = { top: 0, bottom: 0, left: 0, right: 0 };
const useInsets = () => useContext(SafeAreaInsetsContext) ?? NO_INSETS;

/** Home stays open below the others, so a conversation goes on while you look around. */
export function useGoTo(): (to: Place) => void {
  const router = useRouter();
  const path = usePathname();
  return (to) => {
    if (path === to) return;
    if (to === '/home') router.dismissTo('/home');
    else if (path === '/home') router.push(to);
    else router.replace(to);
  };
}

/** The places beside the page: names on a desktop, a narrow rail on a tablet, nothing on a phone. */
export function Shell({ hidden, children }: { hidden: boolean; children: ReactNode }) {
  useLanguage();
  const layout = useLayout();
  return (
    <View style={{ flex: 1, flexDirection: 'row', backgroundColor: colors.bg }}>
      {hidden || layout === 'phone' ? null : layout === 'desktop' ? <Sidebar /> : <Rail />}
      <View style={{ flex: 1, minWidth: 0 }}>{children}</View>
    </View>
  );
}

const isAt = (path: string, p: (typeof PLACES)[number]) => path === p.to || Boolean(p.also && path.startsWith(p.also));

function Sidebar() {
  const path = usePathname();
  const goTo = useGoTo();
  const s = useAgentState();
  return (
    <View style={st.sidebar}>
      <View style={st.brand}>
        <Mark />
        <Text style={st.wordmark}>JARVIS</Text>
      </View>
      <View style={{ gap: 2 }} accessibilityRole="tablist">
        {PLACES.map((p) => {
          const on = isAt(path, p);
          return (
            <Tap
              key={p.to}
              title={t(p.label)}
              role="tab"
              selected={on}
              onPress={() => goTo(p.to)}
              look={({ hovered }) => [st.item, on || hovered ? { backgroundColor: on ? colors.cardHi : colors.card } : null]}
            >
              <Icon name={p.icon} color={on ? colors.text : colors.muted} />
              <Text style={[st.itemText, on ? { color: colors.text } : null]}>{t(p.label)}</Text>
            </Tap>
          );
        })}
      </View>
      <SidebarRoutines />
      <View style={st.foot}>
        <View style={st.pc}>
          <View style={{ paddingTop: 6 }}>
            <Dot tone={s.inControl ? 'warn' : s.tone} />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={[type.secondary, font.medium, { color: colors.text }, atStart()]} numberOfLines={1}>
              {s.pc}
            </Text>
            <Text style={type.small} numberOfLines={1} accessibilityLiveRegion="polite">
              {s.inControl ? t('You have control') : s.title}
            </Text>
          </View>
        </View>
        {s.online && s.stopped ? <Button title={t('Resume JARVIS')} onPress={resumeAgent} /> : <StopButton wide />}
      </View>
    </View>
  );
}

function SidebarRoutines() {
  const routines = useAppState((x) => x.routines);
  const s = useAgentState();
  const goTo = useGoTo();
  const [starting, setStarting] = useState(false);
  const off = starting || !s.online || s.stopped || s.working;
  const run = async (id: number) => {
    setStarting(true);
    try {
      await runRoutine(id);
      goTo('/home');
    } catch (e) {
      notify(t('The routine did not start'), describeError(e));
    } finally {
      setStarting(false);
    }
  };
  return (
    <View style={{ flex: 1, minHeight: 0, marginTop: space.xl }}>
      <Text style={[type.small, { paddingHorizontal: 10, marginBottom: space.sm }]}>{t('Routines')}</Text>
      <ScrollView showsVerticalScrollIndicator={false} contentContainerStyle={{ gap: 2 }}>
        {routines.length === 0 ? (
          <Text style={[type.small, { paddingHorizontal: 10 }]}>
            {t('Save a finished task to run it again from here')}
          </Text>
        ) : null}
        {routines.map((r) => (
          <Tap
            key={r.routine_id}
            title={t('Run {name}', { name: r.name })}
            disabled={off}
            onPress={() => void run(r.routine_id)}
            look={({ hovered }) => [st.item, { opacity: off ? 0.5 : 1 }, hovered ? { backgroundColor: colors.card } : null]}
          >
            {({ hovered }) => (
              <>
                <Icon name="play" size={16} color={hovered ? colors.accent : colors.muted} />
                <Text style={[st.itemText, { flex: 1 }, atStart()]} numberOfLines={1}>
                  {r.name}
                </Text>
              </>
            )}
          </Tap>
        ))}
      </ScrollView>
    </View>
  );
}

function Rail() {
  const path = usePathname();
  const goTo = useGoTo();
  const insets = useInsets();
  return (
    <View style={[st.rail, { paddingTop: insets.top + space.lg, paddingBottom: insets.bottom + space.lg }]}>
      <Mark size={24} />
      <View style={{ gap: space.xs, marginTop: space.lg, flex: 1 }} accessibilityRole="tablist">
        {PLACES.map((p) => {
          const on = isAt(path, p);
          return (
            <Tap
              key={p.to}
              title={t(p.label)}
              role="tab"
              selected={on}
              onPress={() => goTo(p.to)}
              look={({ hovered }) => [st.railItem, on || hovered ? { backgroundColor: on ? colors.cardHi : colors.card } : null]}
            >
              <Icon name={p.icon} size={20} color={on ? colors.text : colors.muted} />
              <Text style={[type.small, { fontSize: 12, lineHeight: 16 }, on ? { color: colors.text } : null]}>
                {t(p.label)}
              </Text>
            </Tap>
          );
        })}
      </View>
    </View>
  );
}

/** The top of a page beside the sidebar or rail; phones have the header of the system. */
export function PageHeader({
  title,
  back,
  stop = true,
  children,
}: {
  title: string;
  /** Leads to the page above this one. */
  back?: () => void;
  /** Off where the page has its own STOP. */
  stop?: boolean;
  children?: ReactNode;
}) {
  const layout = useLayout();
  const insets = useInsets();
  if (layout === 'phone') return null;
  return (
    <View style={[st.header, { paddingTop: insets.top, height: 60 + insets.top }]}>
      {back ? (
        <View style={{ marginStart: -space.sm }}>
          <IconButton icon="back" title={t('Back')} size={36} onPress={back} />
        </View>
      ) : null}
      <Text accessibilityRole="header" style={[type.heading, { fontSize: 16, flex: 1 }]} numberOfLines={1}>
        {title}
      </Text>
      {children}
      {stop && layout === 'tablet' ? <StopButton /> : null}
    </View>
  );
}

const st = StyleSheet.create({
  sidebar: {
    width: 248,
    padding: space.md,
    backgroundColor: colors.deep,
    borderEndWidth: 1,
    borderEndColor: colors.border,
  },
  brand: { flexDirection: 'row', alignItems: 'center', gap: 10, height: 36, paddingHorizontal: 10, marginBottom: space.lg },
  wordmark: { ...font.medium, color: colors.text, fontSize: 15, letterSpacing: 0.6 },
  item: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    height: 34,
    paddingHorizontal: 10,
    borderRadius: radius.md,
  },
  itemText: { ...type.secondary, ...font.medium },
  foot: { gap: space.md, paddingTop: space.md },
  pc: { flexDirection: 'row', gap: 10, paddingHorizontal: 10 },
  rail: {
    width: 88,
    alignItems: 'center',
    paddingHorizontal: space.sm,
    backgroundColor: colors.deep,
    borderEndWidth: 1,
    borderEndColor: colors.border,
  },
  railItem: { width: 72, height: 60, gap: space.xs, alignItems: 'center', justifyContent: 'center', borderRadius: radius.md },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    paddingHorizontal: space.xl,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
});
