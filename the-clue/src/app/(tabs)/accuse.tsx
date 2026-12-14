// 화면 9. 범인 지목
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import { api } from '@/api/client';
import type { Clue, PublicSuspect } from '@/api/types';
import { Avatar, Button, Card, ErrorText, Screen, SectionLabel } from '@/components/ui';
import { useGameId } from '@/state/session';
import { colors, font, radius, space } from '@/theme';

const NO_CULPRIT = 'none';

export default function AccuseScreen() {
  const gameId = useGameId();
  const [suspects, setSuspects] = useState<PublicSuspect[]>([]);
  const [clues, setClues] = useState<Clue[]>([]);
  const [pick, setPick] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useFocusEffect(
    useCallback(() => {
      if (!gameId) return;
      api.getGame(gameId).then((g) => setSuspects(g.suspects), () => {});
      api.getNotebook(gameId).then((n) => setClues(n.clues), () => {});
    }, [gameId]),
  );

  const toggleClue = (id: string) =>
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length >= 2 ? [p[1], id] : [...p, id]));

  const ready = !!pick && picked.length === 2;
  const suspectName = pick === NO_CULPRIT ? '범인 없음' : suspects.find((s) => s.id === pick)?.name;

  async function submit() {
    if (!pick || picked.length !== 2) return;
    setBusy(true);
    setError(null);
    try {
      await api.accuse(gameId, { suspect_id: pick, clue_ids: [picked[0], picked[1]] });
      setConfirm(false);
      router.replace('/result');
    } catch (e) {
      setError(e instanceof Error ? e.message : '제출하지 못했어요');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen
      edges={['top']}
      footer={
        <>
          <Button label="지목하기" icon="☝️" disabled={!ready} onPress={() => setConfirm(true)} />
          {!ready ? (
            <Text style={[font.small, { textAlign: 'center' }]}>
              {!pick ? '범인으로 생각하는 사람을 고르세요' : `근거 단서를 ${2 - picked.length}개 더 고르세요`}
            </Text>
          ) : null}
        </>
      }
    >
      <Text style={font.title}>범인 지목</Text>
      <View style={styles.warn}>
        <Text style={styles.warnText}>⚠️ 지목은 단 한 번만 제출할 수 있어요. 제출하면 게임이 끝나고 진상이 공개됩니다.</Text>
      </View>

      <SectionLabel>1. 범인은 누구인가요?</SectionLabel>
      <View style={styles.suspectGrid}>
        {suspects.map((s) => {
          const on = s.id === pick;
          return (
            <Pressable
              key={s.id}
              accessibilityRole="radio"
              accessibilityState={{ selected: on }}
              onPress={() => setPick(s.id)}
              style={[styles.suspect, suspects.length === 4 && { flexBasis: '45%' }, on && styles.suspectOn]}
            >
              <Avatar id={s.id} name={s.name} size={56} />
              <Text style={[font.body, { fontWeight: '800', marginTop: space.sm }]}>{s.name}</Text>
              <Text style={[font.small, { textAlign: 'center' }]} numberOfLines={1}>
                {s.role}
              </Text>
              {on ? <Text style={styles.check}>범인 지목</Text> : null}
            </Pressable>
          );
        })}
      </View>
      <Pressable
        accessibilityRole="radio"
        accessibilityState={{ selected: pick === NO_CULPRIT }}
        onPress={() => setPick(NO_CULPRIT)}
        style={[styles.none, pick === NO_CULPRIT && styles.suspectOn]}
      >
        <Text style={[font.body, { fontWeight: '800' }]}>🤷 범인 없음</Text>
        <Text style={[font.small, { textAlign: 'center' }]}>사고·실수처럼 범인이 없는 일이라고 생각하면 고르세요</Text>
      </Pressable>

      <SectionLabel>2. 근거 단서 2개 ({picked.length}/2)</SectionLabel>
      {clues.length < 2 ? (
        <Card>
          <Text style={font.small}>근거로 낼 단서가 {clues.length}개뿐이에요. 지도에서 단서를 더 찾아 보세요.</Text>
        </Card>
      ) : null}
      <View style={{ gap: space.sm }}>
        {clues.map((c) => {
          const idx = picked.indexOf(c.id);
          const on = idx >= 0;
          return (
            <Pressable key={c.id} accessibilityRole="checkbox" accessibilityState={{ checked: on }} onPress={() => toggleClue(c.id)} style={[styles.clue, on && styles.clueOn]}>
              <View style={[styles.num, on && { backgroundColor: colors.accent, borderColor: colors.accent }]}>
                <Text style={{ color: on ? '#1A1405' : colors.textMute, fontWeight: '900' }}>{on ? idx + 1 : ''}</Text>
              </View>
              <View style={{ flex: 1 }}>
                <Text style={styles.clueMeta}>
                  단서 {c.id.replace('c', '#')} · {c.place_name}
                </Text>
                <Text style={font.body}>{c.text}</Text>
              </View>
            </Pressable>
          );
        })}
      </View>

      <Modal visible={confirm} transparent animationType="fade" onRequestClose={() => setConfirm(false)}>
        <View style={styles.modalBg}>
          <View style={styles.modal}>
            <Text style={[font.h2, { textAlign: 'center' }]}>정말 제출할까요?</Text>
            <Text style={[font.body, { textAlign: 'center', color: colors.textDim }]}>
              범인: <Text style={{ color: colors.accent, fontWeight: '800' }}>{suspectName}</Text>
              {'\n'}근거: 단서 {picked.map((p) => p.replace('c', '#')).join(', ')}
            </Text>
            <Text style={[font.small, { textAlign: 'center', color: colors.danger }]}>제출 후에는 바꿀 수 없어요.</Text>
            <ErrorText>{error}</ErrorText>
            <Button label="제출하기" variant="danger" loading={busy} onPress={submit} />
            <Button label="다시 생각해 볼게요" variant="ghost" onPress={() => setConfirm(false)} />
          </View>
        </View>
      </Modal>
    </Screen>
  );
}

const styles = StyleSheet.create({
  warn: { backgroundColor: colors.dangerDim, borderRadius: radius.md, padding: space.md, marginTop: space.md },
  warnText: { color: '#FFB4B2', fontSize: 13, lineHeight: 19, fontWeight: '600' },
  suspectGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  suspect: {
    flexGrow: 1,
    flexBasis: '30%',
    alignItems: 'center',
    backgroundColor: colors.surface,
    borderWidth: 2,
    borderColor: colors.border,
    borderRadius: radius.lg,
    paddingVertical: space.lg,
    paddingHorizontal: space.sm,
  },
  none: {
    alignItems: 'center',
    gap: 4,
    marginTop: space.sm,
    backgroundColor: colors.surface,
    borderWidth: 2,
    borderColor: colors.border,
    borderRadius: radius.lg,
    padding: space.md,
  },
  suspectOn: { borderColor: colors.accent, backgroundColor: colors.accentDim },
  check: { marginTop: 6, color: colors.accent, fontSize: 11, fontWeight: '900' },
  clue: {
    flexDirection: 'row',
    gap: space.md,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    padding: space.md,
  },
  clueOn: { borderColor: colors.accent },
  clueMeta: { color: colors.textMute, fontSize: 12, fontWeight: '700', marginBottom: 2 },
  num: { width: 26, height: 26, borderRadius: 13, borderWidth: 2, borderColor: colors.border, alignItems: 'center', justifyContent: 'center' },
  modalBg: { flex: 1, backgroundColor: '#000b', justifyContent: 'center', padding: space.xl },
  modal: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: space.xl, gap: space.md, borderWidth: 1, borderColor: colors.border },
});
