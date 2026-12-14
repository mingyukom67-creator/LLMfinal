// 화면 10. 결과·해설
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Share, StyleSheet, Text, View } from 'react-native';
import { api } from '@/api/client';
import type { ResultRes } from '@/api/types';
import { Avatar, Button, Card, ErrorText, Loading, Screen, SectionLabel } from '@/components/ui';
import { formatClock } from '@/lib/geo';
import { useLocation } from '@/state/location';
import { useGameId, useSession } from '@/state/session';
import { colors, font, radius, space } from '@/theme';

export default function ResultScreen() {
  const gameId = useGameId();
  const { setGameId } = useSession();
  const { setSimulated } = useLocation();
  const [r, setR] = useState<ResultRes | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!gameId) return router.replace('/new');
    api.getResult(gameId).then(setR, (e) => setError(e.message));
  }, [gameId]);

  if (!r) return <Screen scroll={false}>{error ? <ErrorText>{error}</ErrorText> : <Loading label="진상을 정리하는 중" />}</Screen>;

  const noCulprit = r.solution.culprit_id === 'none';
  const share = () =>
    Share.share({
      message: `🔍 The Clue 「${r.title}」\n${r.correct ? '범인을 잡았어요!' : '범인을 놓쳤어요…'} 점수 ${r.stats.score}점 · ${formatClock(r.stats.elapsed_sec)} · 질문 ${r.stats.questions_used}회`,
    }).catch(() => {});

  const again = () => {
    setGameId(null);
    setSimulated(null);
    router.replace('/new');
  };

  return (
    <Screen
      footer={
        <>
          <Button label="결과 공유하기" icon="📤" onPress={share} />
          <Button label="새 사건 만들기" variant="secondary" onPress={again} />
        </>
      }
    >
      <View style={[styles.hero, { borderColor: r.correct ? colors.success : colors.danger }]}>
        <Text style={{ fontSize: 52 }}>{r.correct ? '🎉' : '🕳️'}</Text>
        <Text style={[font.title, { textAlign: 'center' }]}>{r.correct ? '사건 해결!' : '범인을 놓쳤어요'}</Text>
        <Text style={[font.body, { color: colors.textDim, textAlign: 'center' }]}>
          {noCulprit
            ? r.correct
              ? '범인이 없는 사건이었어요. 이유를 맞혔어요.'
              : `당신은 ${r.accused.suspect_name}을(를) 지목했지만, 이 사건은 범인이 없는 일이었어요.`
            : r.correct
              ? `${r.solution.culprit_name}이(가) 범인이었어요.`
              : `당신은 ${r.accused.suspect_name}을(를) 지목했지만, 진범은 ${r.solution.culprit_name}이었어요.`}
        </Text>
      </View>

      <View style={styles.stats}>
        <Stat label="점수" value={`${r.stats.score}`} big />
        <Stat label="소요 시간" value={formatClock(r.stats.elapsed_sec)} />
        <Stat label="질문 수" value={`${r.stats.questions_used}회`} />
        <Stat label="단서" value={`${r.stats.clues_found}/${r.stats.clues_total}`} />
      </View>

      <SectionLabel>해설</SectionLabel>
      <Card style={{ gap: space.md }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md }}>
          {noCulprit ? <Text style={{ fontSize: 32 }}>🤷</Text> : <Avatar id={r.solution.culprit_id} name={r.solution.culprit_name} />}
          <Text style={font.h2}>{noCulprit ? '범인 없음 · 이유' : `진범 ${r.solution.culprit_name}`}</Text>
        </View>
        <Text style={font.body}>{r.solution.explanation}</Text>
        <Text style={font.caption}>결정적 단서</Text>
        {r.solution.key_clues.map((c) => {
          const hit = r.accused.clue_ids.includes(c.id);
          return (
            <View key={c.id} style={styles.keyClue}>
              <Text style={{ color: hit ? colors.success : colors.textMute, fontWeight: '900' }}>{hit ? '✓' : '·'}</Text>
              <Text style={[font.small, { flex: 1, color: colors.text }]}>{c.text}</Text>
            </View>
          );
        })}
      </Card>

      <SectionLabel>진상 타임라인</SectionLabel>
      <Card>
        {r.truth_timeline.map((t, i) => (
          <View key={i} style={styles.tlRow}>
            <Text style={styles.tlTime}>{t.time}</Text>
            <View style={styles.tlLineWrap}>
              <View style={styles.tlDot} />
              {i < r.truth_timeline.length - 1 ? <View style={styles.tlLine} /> : null}
            </View>
            <View style={{ flex: 1, paddingBottom: space.md }}>
              <Text style={font.body}>{t.event}</Text>
              {t.place_name ? <Text style={font.small}>📍 {t.place_name}</Text> : null}
            </View>
          </View>
        ))}
      </Card>

      <SectionLabel>공유 카드</SectionLabel>
      <View style={styles.shareCard}>
        <Text style={styles.shareBrand}>THE CLUE</Text>
        <Text style={styles.shareTitle}>{r.title}</Text>
        <Text style={styles.shareResult}>{r.correct ? 'CASE CLOSED' : 'UNSOLVED'}</Text>
        <View style={styles.shareRow}>
          <Text style={styles.shareStat}>{r.stats.score}점</Text>
          <Text style={styles.shareStat}>{formatClock(r.stats.elapsed_sec)}</Text>
          <Text style={styles.shareStat}>질문 {r.stats.questions_used}회</Text>
        </View>
      </View>
    </Screen>
  );
}

function Stat({ label, value, big }: { label: string; value: string; big?: boolean }) {
  return (
    <View style={styles.stat}>
      <Text style={[styles.statValue, big && { color: colors.accent }]}>{value}</Text>
      <Text style={font.caption}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  hero: { alignItems: 'center', gap: space.sm, padding: space.xl, borderRadius: radius.lg, borderWidth: 2, backgroundColor: colors.surface, marginTop: space.md },
  stats: { flexDirection: 'row', gap: space.sm, marginTop: space.md },
  stat: { flex: 1, alignItems: 'center', backgroundColor: colors.surface, borderRadius: radius.md, paddingVertical: space.md, borderWidth: 1, borderColor: colors.border, gap: 2 },
  statValue: { color: colors.text, fontSize: 18, fontWeight: '900', fontVariant: ['tabular-nums'] },
  keyClue: { flexDirection: 'row', gap: space.sm },
  tlRow: { flexDirection: 'row', gap: space.md },
  tlTime: { width: 46, color: colors.accent, fontWeight: '800', fontVariant: ['tabular-nums'] },
  tlLineWrap: { width: 10, alignItems: 'center' },
  tlDot: { width: 10, height: 10, borderRadius: 5, backgroundColor: colors.accent, marginTop: 6 },
  tlLine: { flex: 1, width: 2, backgroundColor: colors.border, marginTop: 2 },
  shareCard: { backgroundColor: colors.paper, borderRadius: radius.lg, padding: space.xl, alignItems: 'center', gap: 6 },
  shareBrand: { color: '#8A2C2C', fontWeight: '900', fontSize: 12, letterSpacing: 2 },
  shareTitle: { color: colors.ink, fontWeight: '900', fontSize: 20, textAlign: 'center' },
  shareResult: { color: '#B23A3A', fontWeight: '900', fontSize: 26, letterSpacing: 4, borderWidth: 3, borderColor: '#B23A3A', paddingHorizontal: 12, marginVertical: space.sm, transform: [{ rotate: '-4deg' }] },
  shareRow: { flexDirection: 'row', gap: space.lg },
  shareStat: { color: '#5A5246', fontWeight: '800' },
});
