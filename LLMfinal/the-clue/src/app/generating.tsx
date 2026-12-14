// 화면 3. 생성 대기 — GET /games/{id}/status 를 2초마다 호출
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Animated, StyleSheet, Text, View } from 'react-native';
import { api } from '@/api/client';
import type { GameStatusRes } from '@/api/types';
import { Button, Card, ProgressBar, Screen, SectionLabel } from '@/components/ui';
import { useGameId } from '@/state/session';
import { colors, font, space } from '@/theme';

const STEPS = [
  { title: '동네 장소 찾는 중', sub: '편의점·카페·명소 등 후보 장소 수집' },
  { title: '단서 장소 고르기', sub: '반경 안에서 사건에 필요한 만큼(3~8곳)' },
  { title: '사건 설계', sub: '범인·용의자·타임라인 만들기' },
  { title: '모순 검사', sub: '알리바이·이동 시간 충돌 확인' },
  { title: '풀 수 있는지 검증', sub: 'AI 탐정이 직접 풀어보는 중' },
  { title: '단서와 대사 쓰는 중', sub: '프롤로그·단서 문장·용의자 말투' },
];

const POLL_MS = 2000;

export default function GeneratingScreen() {
  const gameId = useGameId();
  const [status, setStatus] = useState<GameStatusRes | null>(null);
  const [netError, setNetError] = useState(false);
  const [fade] = useState(() => new Animated.Value(0));

  useEffect(() => {
    if (!gameId) {
      router.replace('/new');
      return;
    }
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const s = await api.getStatus(gameId);
        if (!alive) return;
        setNetError(false);
        setStatus(s);
        if (s.status === 'ready' || s.status === 'playing') {
          timer = setTimeout(() => router.replace('/briefing'), 800);
          return;
        }
        if (s.status === 'failed') {
          router.replace({ pathname: '/new', params: { error: s.error ?? '사건을 만들지 못했어요. 다시 시도해 주세요.' } });
          return;
        }
      } catch {
        if (alive) setNetError(true);
      }
      if (alive) timer = setTimeout(tick, POLL_MS);
    };
    tick();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [gameId]);

  useEffect(() => {
    if (status?.prologue) Animated.timing(fade, { toValue: 1, duration: 600, useNativeDriver: true }).start();
  }, [status?.prologue, fade]);

  const cancel = () => {
    if (gameId) api.cancelGame(gameId).catch(() => {});
    router.replace('/new');
  };

  const step = status?.step ?? 1;
  const progress = status?.progress ?? 2;
  const ready = status?.status === 'ready';

  return (
    <Screen footer={<Button label="취소하고 돌아가기" variant="ghost" onPress={cancel} />}>
      <Text style={font.title}>{ready ? '사건이 준비됐어요' : '사건을 만드는 중'}</Text>
      <Text style={[font.small, { marginTop: 4 }]}>보통 1~3분 걸려요. 화면을 켜 둔 채 기다려 주세요.</Text>
      {status?.queue_ahead ? (
        <Card style={{ marginTop: space.md }}>
          <Text style={font.body}>⏳ 앞에 사건 {status.queue_ahead}개를 만드는 중이에요</Text>
          <Text style={font.small}>사건은 한 번에 하나씩 만들어요. 차례가 오면 바로 시작돼요.</Text>
        </Card>
      ) : null}

      <View style={{ marginTop: space.xl, gap: space.sm }}>
        <View style={styles.progressHead}>
          <Text style={font.h2}>{progress}%</Text>
          <Text style={font.small}>
            {step}/6 단계{netError ? ' · 연결이 불안정해요' : ''}
          </Text>
        </View>
        <ProgressBar value={progress} height={10} />
      </View>

      <SectionLabel>진행 단계</SectionLabel>
      <Card style={{ gap: space.md }}>
        {STEPS.map((s, i) => {
          const n = i + 1;
          const state = ready || n < step ? 'done' : n === step ? 'doing' : 'todo';
          return (
            <View key={s.title} style={styles.stepRow}>
              <View style={[styles.stepDot, state === 'done' && styles.stepDone, state === 'doing' && styles.stepDoing]}>
                <Text style={[styles.stepDotText, state !== 'todo' && { color: '#1A1405' }]}>{state === 'done' ? '✓' : n}</Text>
              </View>
              <View style={{ flex: 1 }}>
                <Text style={[font.body, state === 'todo' && { color: colors.textMute }]}>{s.title}</Text>
                <Text style={font.small}>{s.sub}</Text>
              </View>
              {state === 'doing' ? <Text style={styles.doing}>진행 중</Text> : null}
            </View>
          );
        })}
      </Card>

      {status?.prologue ? (
        <Animated.View style={{ opacity: fade }}>
          <SectionLabel>프롤로그</SectionLabel>
          <View style={styles.prologue}>
            <Text style={styles.prologueTag}>사건 파일 #001</Text>
            <Text style={styles.prologueText}>{status.prologue}</Text>
          </View>
        </Animated.View>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  progressHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end' },
  stepRow: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  stepDot: {
    width: 28,
    height: 28,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
    justifyContent: 'center',
  },
  stepDone: { backgroundColor: colors.success, borderColor: colors.success },
  stepDoing: { backgroundColor: colors.accent, borderColor: colors.accent },
  stepDotText: { color: colors.textMute, fontWeight: '800', fontSize: 12 },
  doing: { color: colors.accent, fontSize: 12, fontWeight: '700' },
  prologue: { backgroundColor: colors.paper, borderRadius: 6, padding: space.lg, transform: [{ rotate: '-0.6deg' }] },
  prologueTag: { color: '#8A2C2C', fontWeight: '900', fontSize: 12, marginBottom: space.sm, letterSpacing: 1 },
  prologueText: { color: colors.ink, fontSize: 15, lineHeight: 24, fontStyle: 'italic' },
});
