// 화면 7. 수첩 — 단서·타임라인·메모
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '@/api/client';
import type { Clue, NotebookRes, PublicSuspect } from '@/api/types';
import { Avatar, Badge, Button, Loading } from '@/components/ui';
import { useGameId, useSession } from '@/state/session';
import { colors, font, radius, space } from '@/theme';

type Tab = 'clues' | 'timeline' | 'memo';

export default function NotebookScreen() {
  const gameId = useGameId();
  const { clearNewClues } = useSession();
  const [tab, setTab] = useState<Tab>('clues');
  const [data, setData] = useState<NotebookRes | null>(null);
  const [suspects, setSuspects] = useState<PublicSuspect[]>([]);
  const [presenting, setPresenting] = useState<Clue | null>(null);

  useFocusEffect(
    useCallback(() => {
      if (!gameId) return;
      api.getNotebook(gameId).then(setData, () => {});
      clearNewClues();
    }, [gameId, clearNewClues]),
  );
  useEffect(() => {
    if (gameId) api.getGame(gameId).then((g) => setSuspects(g.suspects), () => {});
  }, [gameId]);

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <View style={styles.head}>
        <Text style={font.title}>수첩</Text>
        <Text style={font.small}>
          단서 {data?.clues.length ?? 0}/{(data?.clues.length ?? 0) + (data?.locked.length ?? 0)}
        </Text>
      </View>
      <View style={styles.tabs}>
        {(
          [
            ['clues', '단서'],
            ['timeline', '타임라인'],
            ['memo', '메모'],
          ] as const
        ).map(([k, label]) => (
          <Pressable key={k} onPress={() => setTab(k)} style={[styles.tab, tab === k && styles.tabOn]}>
            <Text style={[styles.tabText, tab === k && { color: colors.accent }]}>{label}</Text>
          </Pressable>
        ))}
      </View>

      {!data ? (
        <Loading />
      ) : tab === 'clues' ? (
        <ScrollView contentContainerStyle={styles.list}>
          {data.clues.length === 0 ? <Text style={[font.small, { textAlign: 'center', marginTop: space.xl }]}>아직 찾은 단서가 없어요. 지도에서 첫 장소로 가 보세요.</Text> : null}
          {data.clues.map((c) => (
            <View key={c.id} style={styles.clueCard}>
              <View style={styles.clueHead}>
                <Text style={styles.clueId}>단서 {c.id.replace('c', '#')}</Text>
                <Text style={styles.cluePlace}>📍 {c.place_name}</Text>
                {c.is_new ? <Badge label="새 단서" tone="danger" /> : null}
              </View>
              <Text style={styles.clueText}>{c.text}</Text>
              <Pressable onPress={() => setPresenting(c)} style={styles.present}>
                <Text style={styles.presentText}>증거로 제시하기 →</Text>
              </Pressable>
            </View>
          ))}
          {data.locked.map((c) => (
            <View key={c.id} style={styles.lockedCard}>
              <Text style={{ fontSize: 20 }}>🔒</Text>
              <View style={{ flex: 1 }}>
                <Text style={[font.body, { color: colors.textDim }]}>잠긴 단서</Text>
                <Text style={font.small}>{c.place_name ? `‘${c.place_name}’에서 현장 인증하면 열려요` : '지도의 단서 장소에서 현장 인증하면 열려요'}</Text>
              </View>
            </View>
          ))}
        </ScrollView>
      ) : tab === 'timeline' ? (
        <ScrollView contentContainerStyle={styles.list}>
          {data.timeline.length === 0 ? <Text style={[font.small, { textAlign: 'center', marginTop: space.xl }]}>단서와 진술에서 시각이 나오면 여기에 정리돼요.</Text> : null}
          {data.timeline.map((t, i) => (
            <View key={i} style={styles.tlRow}>
              <Text style={styles.tlTime}>{t.time}</Text>
              <View style={styles.tlLineWrap}>
                <View style={[styles.tlDot, t.source === 'statement' && { backgroundColor: colors.danger }]} />
                {i < data.timeline.length - 1 ? <View style={styles.tlLine} /> : null}
              </View>
              <View style={{ flex: 1, paddingBottom: space.lg }}>
                <Text style={font.body}>{t.text}</Text>
                <Text style={font.caption}>{t.source === 'clue' ? '단서' : '진술 변화'}</Text>
              </View>
            </View>
          ))}
        </ScrollView>
      ) : (
        <MemoTab gameId={gameId} initial={data.memo} onSaved={(memo) => setData((d) => (d ? { ...d, memo } : d))} />
      )}

      <Modal visible={!!presenting} transparent animationType="slide" onRequestClose={() => setPresenting(null)}>
        <Pressable style={styles.backdrop} onPress={() => setPresenting(null)} />
        <View style={styles.sheet}>
          <Text style={font.h2}>누구에게 제시할까요?</Text>
          <Text style={[font.small, { marginBottom: space.md }]} numberOfLines={2}>
            {presenting?.text}
          </Text>
          {suspects.map((s) => (
            <Pressable
              key={s.id}
              style={styles.suspectRow}
              onPress={() => {
                const clueId = presenting!.id;
                setPresenting(null);
                router.navigate({ pathname: '/(tabs)/suspects/[sid]', params: { sid: s.id, evidence: clueId } });
              }}
            >
              <Avatar id={s.id} name={s.name} size={36} />
              <Text style={font.body}>
                {s.name} <Text style={font.small}>· {s.role}</Text>
              </Text>
            </Pressable>
          ))}
          <Button label="취소" variant="ghost" onPress={() => setPresenting(null)} />
        </View>
      </Modal>
    </SafeAreaView>
  );
}

function MemoTab({ gameId, initial, onSaved }: { gameId: string; initial: string; onSaved: (m: string) => void }) {
  const [text, setText] = useState(initial);
  const [state, setState] = useState<'idle' | 'saving' | 'saved'>('idle');
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  function change(v: string) {
    setText(v);
    setState('saving');
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      await api.putMemo(gameId, v).catch(() => {});
      onSaved(v);
      setState('saved');
    }, 800);
  }
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  return (
    <View style={{ flex: 1, padding: space.lg }}>
      <TextInput
        multiline
        value={text}
        onChangeText={change}
        placeholder={'추리를 적어 두세요.\n예) 이서연 21시 퇴근? 카페 마감 기록 확인 필요'}
        placeholderTextColor="#8C836F"
        style={styles.memo}
        textAlignVertical="top"
      />
      <Text style={[font.small, { textAlign: 'right', marginTop: space.sm }]}>
        {state === 'saving' ? '저장 중…' : state === 'saved' ? '자동 저장됨' : '입력하면 자동 저장돼요'}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end', paddingHorizontal: space.lg, paddingTop: space.md },
  tabs: { flexDirection: 'row', marginTop: space.md, borderBottomWidth: 1, borderBottomColor: colors.border, paddingHorizontal: space.lg },
  tab: { paddingVertical: space.md, marginRight: space.xl, borderBottomWidth: 2, borderBottomColor: 'transparent' },
  tabOn: { borderBottomColor: colors.accent },
  tabText: { color: colors.textDim, fontWeight: '700', fontSize: 15 },
  list: { padding: space.lg, gap: space.md },
  clueCard: { backgroundColor: colors.paper, borderRadius: 6, padding: space.lg, gap: space.sm },
  clueHead: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  clueId: { color: '#8A2C2C', fontWeight: '900', fontSize: 12 },
  cluePlace: { color: '#6B6352', fontSize: 12, flex: 1 },
  clueText: { color: colors.ink, fontSize: 15, lineHeight: 23 },
  present: { alignSelf: 'flex-end', paddingVertical: 4 },
  presentText: { color: '#8A5A00', fontWeight: '800', fontSize: 13 },
  lockedCard: {
    flexDirection: 'row',
    gap: space.md,
    alignItems: 'center',
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: colors.border,
    borderRadius: radius.md,
    padding: space.lg,
  },
  tlRow: { flexDirection: 'row', gap: space.md },
  tlTime: { width: 48, color: colors.accent, fontWeight: '800', fontVariant: ['tabular-nums'], paddingTop: 1 },
  tlLineWrap: { width: 12, alignItems: 'center' },
  tlDot: { width: 12, height: 12, borderRadius: 6, backgroundColor: colors.accent, marginTop: 5 },
  tlLine: { flex: 1, width: 2, backgroundColor: colors.border, marginTop: 2 },
  memo: { flex: 1, backgroundColor: colors.paper, borderRadius: 6, padding: space.lg, color: colors.ink, fontSize: 16, lineHeight: 26 },
  backdrop: { flex: 1, backgroundColor: '#0008' },
  sheet: { backgroundColor: colors.surface, padding: space.lg, borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg, gap: space.sm, paddingBottom: space.xxl },
  suspectRow: { flexDirection: 'row', alignItems: 'center', gap: space.md, paddingVertical: space.sm },
});
