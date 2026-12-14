// 화면 2. 새 사건 만들기
import * as Location from 'expo-location';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { api } from '@/api/client';
import type { TestCasesRes, Theme, Tier } from '@/api/types';
import { KakaoMap } from '@/components/kakao/KakaoMap';
import { Button, Card, Checkbox, ErrorText, Screen, SectionLabel, Segmented } from '@/components/ui';
import { useAuth } from '@/state/auth';
import { DEFAULT_LOCATION } from '@/lib/geo';
import { PLAYERS_MIN as DEFAULT_PLAYERS, questionsFor } from '@/lib/players';
import { CASE_NUMBERS, CASE_TITLES, difficultyFor, levelLabel, questionBonusFor } from '@/lib/caseTemplates';
import { THEMES } from '@/lib/themes';
import { useLocation } from '@/state/location';
import { useSession } from '@/state/session';
import { colors, font, space } from '@/theme';


const TIERS: { id: Tier; name: string; points: string[] }[] = [
  {
    id: 'free',
    name: '무료',
    points: ['검증된 추리 뼈대', '문장은 단순할 수 있음'],
  },
  {
    id: 'paid',
    name: '유료',
    points: ['새 트릭과 반전', '자연스러운 심문 대사'],
  },
];

export default function NewGameScreen() {
  const params = useLocalSearchParams<{ error?: string }>();
  const { position, permission } = useLocation();
  const { setGameId } = useSession();
  const [theme, setTheme] = useState<Theme>('theft');
  const [caseNo, setCaseNo] = useState<number>(0);
  const [tier, setTier] = useState<Tier>('free');
  const [duration, setDuration] = useState<40 | 60>(40);
  const [radius, setRadius] = useState<500 | 1000>(1000);
  const [address, setAddress] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(params.error ?? null);
  const { isAdmin } = useAuth();
  const [testMode, setTestMode] = useState(false);
  const [testCases, setTestCases] = useState<TestCasesRes['available'] | null>(null);

  const here = position ?? DEFAULT_LOCATION;

  // 관리자: 미리 만들어 둔 테스트 사건 목록
  useEffect(() => {
    if (!isAdmin) return;
    api.listTestCases().then((r) => setTestCases(r.available), () => setTestCases({}));
  }, [isAdmin]);
  const readyNos = testCases?.[theme] ?? [];
  const readyAll = Object.entries(testCases ?? {}).flatMap(([t, nos]) => (nos ?? []).map((n) => `${THEMES.find((x) => x.id === t)?.label ?? t} ${n}번`));

  useEffect(() => {
    if (!position || Platform.OS === 'web') return;
    Location.reverseGeocodeAsync({ latitude: position.lat, longitude: position.lng })
      .then((r) => {
        const a = r[0];
        if (a) setAddress([a.city ?? a.region, a.district, a.street].filter(Boolean).join(' '));
      })
      .catch(() => {});
  }, [position?.lat, position?.lng]); // eslint-disable-line react-hooks/exhaustive-deps

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const res = await api.createGame({
        lat: here.lat,
        lng: here.lng,
        players: DEFAULT_PLAYERS, // 인원 선택은 없앰: 질문 수는 기본 15회 + 사건 번호 가감
        duration_min: duration,
        difficulty: difficultyFor(caseNo),
        radius_m: radius,
        themes: [theme],
        case_no: caseNo,
        tier,
        ...(testMode ? { test: true } : {}),
      });
      setGameId(res.game_id);
      router.replace('/generating');
    } catch (e) {
      setError(e instanceof Error ? e.message : '사건을 만들지 못했어요');
    } finally {
      setBusy(false);
    }
  }

  const pickTheme = (id: Theme) => {
    setTheme(id);
    setCaseNo(0);
  };

  const walkMin = Math.round((radius * 2 * 1.3) / 70); // 대략 지름을 굽은 길로 걷는 시간

  return (
    <Screen
      footer={
        <>
          <Button
            label={testMode ? '테스트 사건 바로 시작' : '이 동네로 사건 만들기'}
            icon={testMode ? '⚡' : '🕵️'}
            onPress={create}
            loading={busy}
            disabled={testMode && readyAll.length === 0}
          />
          <ErrorText>{error}</ErrorText>
        </>
      }
    >
      <Text style={font.title}>새 사건 만들기</Text>
      <Text style={[font.small, { marginTop: 4 }]}>지금 있는 곳을 중심으로, 고른 테마와 사건으로 이야기를 만들어요.</Text>

      <SectionLabel>현재 위치</SectionLabel>
      <Card style={styles.locCard}>
        <Text style={{ fontSize: 22 }}>📍</Text>
        <View style={{ flex: 1 }}>
          <Text style={font.body}>{address ?? (position ? '현재 위치' : '위치를 찾는 중…')}</Text>
          <Text style={font.small}>
            {permission !== 'granted' ? '위치 권한이 없어 기본 위치(서울시청)를 씁니다 · ' : ''}
            {here.lat.toFixed(5)}, {here.lng.toFixed(5)}
          </Text>
        </View>
      </Card>

      <SectionLabel>사건 테마 (하나 선택)</SectionLabel>
      <View style={styles.themeGrid}>
        {THEMES.map((t) => {
          const on = theme === t.id;
          return (
            <Pressable
              key={t.id}
              accessibilityRole="radio"
              accessibilityState={{ selected: on }}
              onPress={() => pickTheme(t.id)}
              style={[styles.theme, on && styles.themeOn]}
            >
              <Text style={[styles.themeLabel, on && { color: colors.accent }]}>{t.label}</Text>
              <Text style={styles.themeDesc} numberOfLines={1}>
                {t.desc}
              </Text>
              {on ? <Text style={styles.themeCheck}>✓</Text> : null}
            </Pressable>
          );
        })}
      </View>

      <SectionLabel>사건 고르기 (0 무작위 · 10에 가까울수록 어려움)</SectionLabel>
      <View style={styles.caseGrid}>
        {CASE_NUMBERS.map((n) => {
          const on = caseNo === n;
          return (
            <Pressable
              key={n}
              accessibilityRole="radio"
              accessibilityState={{ selected: on }}
              accessibilityLabel={n === 0 ? '무작위' : `${n}번 ${CASE_TITLES[theme][n - 1]}`}
              onPress={() => setCaseNo(n)}
              style={[styles.caseNo, on && styles.themeOn]}
            >
              <Text style={[styles.caseNoText, on && { color: colors.accent }]}>{n}</Text>
            </Pressable>
          );
        })}
      </View>
      <Card style={{ marginTop: space.sm }}>
        <Text style={font.body}>{caseNo === 0 ? '무작위 사건' : `${caseNo}. ${CASE_TITLES[theme][caseNo - 1]}`}</Text>
        <Text style={font.small}>
          {caseNo === 0 ? '이 테마의 10개 사건 중 하나를 골라 만들어요' : `난이도 ${levelLabel(caseNo)} (${caseNo}/10) · 질문 ${Math.max(8, questionsFor(DEFAULT_PLAYERS) + questionBonusFor(caseNo))}회 · 숫자가 클수록 용의자·함정·거짓 알리바이가 늘고 단서가 간접적이에요`}
        </Text>
      </Card>

      {isAdmin ? (
        <>
          <SectionLabel>테스트 사건 (관리자)</SectionLabel>
          <Card style={{ borderColor: testMode ? colors.accent : colors.border }}>
            <Checkbox
              checked={testMode}
              onToggle={() => setTestMode((v) => !v)}
              label="⚡ 미리 만든 사건으로 바로 시작"
              sub="AI 생성을 기다리지 않고 미리 만들어 검증까지 끝낸 사건을 씁니다. 단서 장소는 지금 위치 주변 실제 장소로 바꿔 넣어요."
            />
            {testMode ? (
              <Text style={[font.small, { marginTop: space.sm, color: readyAll.length ? colors.textDim : colors.danger }]}>
                {testCases == null
                  ? '준비된 사건을 확인하는 중…'
                  : !readyAll.length
                    ? '미리 만든 테스트 사건이 없어요.'
                    : readyNos.length
                      ? `준비된 사건: ${readyAll.join(', ')}${caseNo && !readyNos.includes(caseNo) ? ` · ${caseNo}번은 없어 가장 가까운 번호로 시작해요` : ''}`
                      : `준비된 사건: ${readyAll.join(', ')} · 이 테마에는 없어서 이 사건으로 시작해요`}
              </Text>
            ) : null}
          </Card>
        </>
      ) : null}

      <SectionLabel>생성 모델</SectionLabel>
      <View style={styles.tierRow}>
        {TIERS.map((t) => {
          const on = tier === t.id;
          return (
            <Pressable
              key={t.id}
              accessibilityRole="radio"
              accessibilityState={{ selected: on }}
              onPress={() => setTier(t.id)}
              style={[styles.tier, on && styles.tierOn]}
            >
              <View style={styles.tierHead}>
                <Text style={[styles.tierName, on && { color: colors.accent }]}>{t.name}</Text>
              </View>
              {t.points.map((pt) => (
                <Text key={pt} style={styles.tierPoint}>
                  · {pt}
                </Text>
              ))}
            </Pressable>
          );
        })}
      </View>

      <SectionLabel>플레이 시간</SectionLabel>
      <Segmented<40 | 60>
        value={duration}
        onChange={setDuration}
        options={[
          { label: '40분', value: 40 },
          { label: '60분', value: 60 },
        ]}
      />

      <Text style={[font.small, { marginTop: space.sm }]}>목표 시간이에요. 단서 수는 플레이 시간이 아니라 고른 사건에 따라 정해지고, 시간이 지나도 단서 찾기·심문·지목은 계속할 수 있어요(빨리 풀수록 점수 보너스).</Text>

      <SectionLabel>반경</SectionLabel>
      <Segmented<500 | 1000>
        value={radius}
        onChange={setRadius}
        options={[
          { label: '500m', value: 500 },
          { label: '1km', value: 1000 },
        ]}
      />

      <SectionLabel>반경 미리보기</SectionLabel>
      <View style={styles.previewWrap}>
        <KakaoMap center={here} radiusM={radius} me={here} height={220} onAddress={setAddress} />
        <View style={styles.previewInner} pointerEvents="none">
          <Text style={styles.previewLabel}>반경 {radius >= 1000 ? '1km' : '500m'} · 끝에서 끝까지 도보 약 {walkMin}분</Text>
        </View>
      </View>
      <Text style={[font.small, { marginTop: space.sm, color: colors.textMute }]}>
        단서 장소는 반경 안에서 사건에 필요한 만큼 고르고, 경로는 보행로만 사용합니다. 플레이 시간과 상관없이 모든 단서를 찾을 수 있어요.
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  tierRow: { flexDirection: 'row', gap: space.sm },
  tier: {
    flex: 1,
    backgroundColor: colors.surface,
    borderWidth: 1.5,
    borderColor: colors.border,
    borderRadius: 12,
    padding: space.md,
    gap: 3,
  },
  tierOn: { borderColor: colors.accent, backgroundColor: colors.accentDim },
  tierHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
  tierName: { color: colors.text, fontWeight: '900', fontSize: 17 },
  tierPoint: { color: colors.textMute, fontSize: 11, lineHeight: 16 },
  themeGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  caseGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  caseNo: {
    width: 44,
    height: 40,
    borderRadius: 10,
    borderWidth: 1.5,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  caseNoText: { color: colors.text, fontWeight: '800', fontSize: 15 },
  theme: {
    width: '31.5%',
    backgroundColor: colors.surface,
    borderWidth: 1.5,
    borderColor: colors.border,
    borderRadius: 12,
    paddingVertical: space.md,
    paddingHorizontal: space.sm,
    alignItems: 'center',
    gap: 2,
  },
  themeOn: { borderColor: colors.accent, backgroundColor: colors.accentDim },
  themeLabel: { color: colors.text, fontWeight: '800', fontSize: 15, marginTop: 4 },
  themeDesc: { color: colors.textMute, fontSize: 10 },
  themeCheck: { position: 'absolute', top: 6, right: 8, color: colors.accent, fontWeight: '900' },
  locCard: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md },
  previewWrap: { borderRadius: 18, overflow: 'hidden', borderWidth: 1, borderColor: colors.border },
  previewInner: { position: 'absolute', left: 0, right: 0, bottom: 10, alignItems: 'center' },
  previewLabel: {
    backgroundColor: '#000a',
    color: colors.text,
    fontSize: 12,
    fontWeight: '700',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
    overflow: 'hidden',
  },
});
