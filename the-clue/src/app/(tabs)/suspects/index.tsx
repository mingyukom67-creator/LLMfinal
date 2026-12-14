// 용의자 탭: 심문할 사람 고르기
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { api } from '@/api/client';
import type { PublicSuspect } from '@/api/types';
import { Avatar, Badge, Card, Screen } from '@/components/ui';
import { useGameId } from '@/state/session';
import { colors, font, space } from '@/theme';

export default function SuspectListScreen() {
  const gameId = useGameId();
  const [suspects, setSuspects] = useState<PublicSuspect[]>([]);
  const [left, setLeft] = useState<number | null>(null);
  const [max, setMax] = useState(15);

  useFocusEffect(
    useCallback(() => {
      if (!gameId) return;
      api.getGame(gameId).then(async (g) => {
        setSuspects(g.suspects);
        if (g.suspects[0]) {
          const t = await api.getThread(gameId, g.suspects[0].id).catch(() => null);
          if (t) {
            setLeft(t.questions_left);
            setMax(t.questions_max);
          }
        }
      }, () => {});
    }, [gameId]),
  );

  return (
    <Screen edges={['top']}>
      <View style={styles.head}>
        <Text style={font.title}>용의자</Text>
        {left != null ? <Badge label={`남은 질문 ${left}/${max}`} tone={left <= 3 ? 'danger' : 'accent'} /> : null}
      </View>
      <Text style={[font.small, { marginBottom: space.lg }]}>질문 {max}회는 모든 용의자에게 함께 써요. 단서를 증거로 내밀면 진술이 바뀔 수 있어요.</Text>
      <View style={{ gap: space.md }}>
        {suspects.map((s) => (
          <Pressable key={s.id} onPress={() => router.push({ pathname: '/(tabs)/suspects/[sid]', params: { sid: s.id } })}>
            {({ pressed }) => (
              <Card style={[styles.row, pressed && { borderColor: colors.accent }]}>
                <Avatar id={s.id} name={s.name} size={52} />
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={font.h2}>{s.name}</Text>
                  <Text style={font.small}>{s.role}</Text>
                  <Text style={styles.quote} numberOfLines={1}>“{s.first_line}”</Text>
                </View>
                <Text style={{ color: colors.accent, fontSize: 20 }}>›</Text>
              </Card>
            )}
          </Pressable>
        ))}
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  quote: { color: colors.textMute, fontSize: 13, fontStyle: 'italic', marginTop: 2 },
});
