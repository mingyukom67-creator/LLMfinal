// 화면 4. 사건 브리핑
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { api } from '@/api/client';
import type { GameBriefingRes } from '@/api/types';
import { Avatar, Badge, Button, Card, ErrorText, Loading, Screen, SectionLabel } from '@/components/ui';
import { themeLabel } from '@/lib/themes';
import { useGameId } from '@/state/session';
import { colors, font, space } from '@/theme';

export default function BriefingScreen() {
  const gameId = useGameId();
  const [data, setData] = useState<GameBriefingRes | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!gameId) return router.replace('/new');
    api.getGame(gameId).then(setData, (e) => setError(e.message));
  }, [gameId]);

  if (!data) {
    return (
      <Screen scroll={false}>
        {error ? <ErrorText>{error}</ErrorText> : <Loading label="사건 파일을 펼치는 중" />}
      </Screen>
    );
  }

  return (
    <Screen footer={<Button label="수사 시작" icon="🗺️" onPress={() => router.replace('/(tabs)/map')} />}>
      <View style={styles.file}>
        <View style={styles.stamp}>
          <Text style={styles.stampText}>{themeLabel(data.theme)} 사건</Text>
        </View>
        <Text style={styles.fileTitle}>{data.title}</Text>
        <Text style={styles.fileBody}>{data.summary}</Text>
        <View style={styles.meta}>
          <Text style={styles.metaText}>⏱ {data.duration_min}분</Text>
          <Text style={styles.metaText}>❓ 질문 {data.questions_max}회</Text>
        </View>
      </View>

      <SectionLabel>용의자</SectionLabel>
      <View style={{ gap: space.md }}>
        {data.suspects.map((s) => (
          <Card key={s.id} style={styles.suspect}>
            <Avatar id={s.id} name={s.name} size={52} />
            <View style={{ flex: 1, gap: 4 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
                <Text style={font.h2}>{s.name}</Text>
                <Badge label={s.role} tone="mute" />
              </View>
              <Text style={styles.quote}>“{s.first_line}”</Text>
            </View>
          </Card>
        ))}
      </View>

      <SectionLabel>수사 방법</SectionLabel>
      <Card style={{ gap: 6 }}>
        <Text style={font.body}>1. 지도의 단서 장소 중 가고 싶은 곳부터 순서 없이 걸어가세요.</Text>
        <Text style={font.body}>2. 반경 50m 안에서 간판을 찍으면 단서가 열려요.</Text>
        <Text style={font.body}>3. 단서를 증거로 내밀며 용의자를 심문하세요.</Text>
        <Text style={font.body}>4. 범인과 근거 단서 2개를 골라 한 번만 지목할 수 있어요.</Text>
        <Text style={font.body}>5. 질문할 때마다 다음 탐정에게 휴대폰을 넘겨 주세요.</Text>
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  file: { backgroundColor: colors.paper, borderRadius: 6, padding: space.xl, marginTop: space.md },
  stamp: {
    position: 'absolute',
    right: 16,
    top: 14,
    borderWidth: 2,
    borderColor: '#B23A3A',
    paddingHorizontal: 8,
    paddingVertical: 2,
    transform: [{ rotate: '8deg' }],
  },
  stampText: { color: '#B23A3A', fontWeight: '900', fontSize: 12 },
  fileTitle: { color: colors.ink, fontSize: 22, fontWeight: '900', marginTop: space.lg, marginBottom: space.md, letterSpacing: -0.5 },
  fileBody: { color: colors.ink, fontSize: 15, lineHeight: 24 },
  meta: { flexDirection: 'row', gap: space.lg, marginTop: space.lg, borderTopWidth: 1, borderTopColor: '#0002', paddingTop: space.md },
  metaText: { color: '#5A5246', fontWeight: '700', fontSize: 13 },
  suspect: { flexDirection: 'row', gap: space.md, alignItems: 'center' },
  quote: { color: colors.textDim, fontSize: 14, lineHeight: 20, fontStyle: 'italic' },
});
