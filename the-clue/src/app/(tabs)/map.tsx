// 화면 5. 지도
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api, isMockApi } from '@/api/client';
import type { MapRes } from '@/api/types';
import { KakaoMap } from '@/components/kakao/KakaoMap';
import { Badge, Button, Loading } from '@/components/ui';
import { distanceM, formatClock, formatDistance, offsetM } from '@/lib/geo';
import { AdminToolsCard } from '@/components/AdminToolsCard';
import { useAdminTools } from '@/state/adminTools';
import { useAuth } from '@/state/auth';
import { useLocation } from '@/state/location';
import { useGameId } from '@/state/session';
import { colors, font, radius, space } from '@/theme';

const VERIFY_RADIUS = 50;

export default function MapScreen() {
  const gameId = useGameId();
  const { position, setSimulated, setSimulateMoving } = useLocation();
  const { isAdmin } = useAuth();
  const { teleport } = useAdminTools();
  const canTeleport = isMockApi || teleport;
  const [map, setMap] = useState<MapRes | null>(null);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [devOpen, setDevOpen] = useState(false);
  // 플레이어가 고른 목표 장소. 없으면 서버가 가장 가까운 미인증 장소를 목표로 줘요.
  const [target, setTarget] = useState<string | null>(null);
  const targetRef = useRef<string | null>(null);
  const posRef = useRef(position);
  useEffect(() => {
    posRef.current = position;
  }, [position]);

  const load = useCallback(async () => {
    if (!gameId) return;
    const m = await api.getMap(gameId, posRef.current ?? undefined, targetRef.current ?? undefined).catch(() => null);
    if (m) {
      setMap(m);
      setRemaining(m.remaining_sec);
    }
  }, [gameId]);

  useFocusEffect(
    useCallback(() => {
      load();
      const t = setInterval(load, 15000);
      return () => clearInterval(t);
    }, [load]),
  );

  // 위치가 크게 바뀌면 경로 다시 받기
  const lastLoadPos = useRef(position);
  useEffect(() => {
    if (!position) return;
    if (!lastLoadPos.current || distanceM(lastLoadPos.current, position) > 25) {
      lastLoadPos.current = position;
      load();
    }
  }, [position, load]);

  const pickTarget = useCallback(
    (id: string | null) => {
      targetRef.current = id;
      setTarget(id);
      load();
    },
    [load],
  );

  // 남은 시간 카운트다운
  useEffect(() => {
    const t = setInterval(() => setRemaining((r) => (r == null ? r : Math.max(0, r - 1))), 1000);
    return () => clearInterval(t);
  }, []);

  if (!map) return <SafeAreaView style={styles.screen}><Loading label="지도를 불러오는 중" /></SafeAreaView>;

  const me = position ?? map.center;
  // 순서와 상관없이, 반경 50m 안에 있는 미인증 장소가 있으면 그곳을 먼저 인증할 수 있게 해요.
  const nearby = map.places.find((p) => !p.verified && p.status !== 'locked' && distanceM(me, p) <= VERIFY_RADIUS);
  const next = nearby ?? map.next_place;
  const dist = next ? distanceM(me, next) : null;
  const inRange = dist != null && dist <= VERIFY_RADIUS;
  const chosen = !!target && next?.id === target;
  const found = map.places.filter((p) => p.verified).length;
  const lowTime = remaining != null && remaining < 300;

  return (
    <View style={styles.screen}>
      <KakaoMap
        center={map.center}
        radiusM={map.radius_m}
        places={map.places}
        me={me}
        route={map.route}
        nextId={next?.id}
        onPressPlace={(p) => {
          if (p.verified) return;
          if (distanceM(me, p) <= VERIFY_RADIUS) router.push({ pathname: '/verify/[placeId]', params: { placeId: p.id } });
          else pickTarget(p.id);
        }}
      />

      <SafeAreaView edges={['top']} style={styles.topBar} pointerEvents="box-none">
        <View style={[styles.pill, lowTime && { borderColor: colors.danger }]}>
          <Text style={styles.pillLabel}>남은 시간</Text>
          <Text style={[styles.pillValue, lowTime && { color: colors.danger }]}>{formatClock(remaining ?? 0)}</Text>
        </View>
        <View style={styles.pill}>
          <Text style={styles.pillLabel}>단서</Text>
          <Text style={styles.pillValue}>
            {found}/{map.places.length}
          </Text>
        </View>
        {isMockApi || isAdmin ? (
          <Pressable onPress={() => setDevOpen((v) => !v)} style={[styles.pill, { paddingHorizontal: 10 }]}>
            <Text style={styles.pillValue}>🛠</Text>
          </Pressable>
        ) : null}
      </SafeAreaView>

      {devOpen ? (
        <View style={styles.dev}>
          <Text style={[font.caption, { color: colors.accent }]}>관리자 테스트 도구</Text>
          {isAdmin ? <AdminToolsCard /> : null}
          {canTeleport ? (
            <>
              <Button
                label="목표 장소 앞으로 이동"
                variant="secondary"
                disabled={!next}
                onPress={() => next && setSimulated(offsetM(next, 12, -18))}
              />
              <Button label="단서 장소에서 150m 떨어지기" variant="secondary" disabled={!next} onPress={() => next && setSimulated(offsetM(next, 150, 0))} />
              <Button label="걷는 중 잠금 켜기" variant="secondary" onPress={() => setSimulateMoving(true)} />
              <Button label="실제 GPS로 되돌리기" variant="ghost" onPress={() => setSimulated(null)} />
            </>
          ) : null}
          <Button label="닫기" variant="ghost" onPress={() => setDevOpen(false)} />
        </View>
      ) : null}

      <View style={styles.sheet}>
        {next ? (
          <>
            <View style={styles.sheetHead}>
              <Badge label={inRange ? '도착한 장소' : chosen ? '내가 고른 장소' : '가장 가까운 장소'} />
              {next.category ? <Text style={font.small}>{next.category}</Text> : null}
            </View>
            <Text style={font.h2}>{next.name ?? '단서 장소'}</Text>
            <Text style={[font.small, { marginTop: 2 }]}>
              {inRange ? '반경 50m 안에 도착했어요' : `${formatDistance(dist ?? 0)} · 도보 약 ${map.route_minutes ?? '-'}분 · 파란 점선을 따라가세요`}
            </Text>
            <Text style={[font.small, { marginTop: 2, color: colors.textMute }]}>
              단서 장소는 순서 없이 갈 수 있어요. 지도에서 다른 장소를 누르면 목표가 바뀌어요.
            </Text>
            <Button
              style={{ marginTop: space.md }}
              label={inRange ? '현장 인증하기' : '도착하면 인증할 수 있어요'}
              icon={inRange ? '📸' : undefined}
              disabled={!inRange}
              onPress={() => router.push({ pathname: '/verify/[placeId]', params: { placeId: next.id } })}
            />
            {teleport && !inRange ? (
              <Button label="이 장소 앞으로 이동 (관리자)" icon="📍" variant="secondary" style={{ marginTop: space.sm }} onPress={() => setSimulated(offsetM(next, 12, -18))} />
            ) : null}
          </>
        ) : (
          <>
            <Text style={font.h2}>모든 단서 장소를 찾았어요</Text>
            <Text style={[font.small, { marginTop: 2 }]}>수첩을 정리하고 용의자를 심문한 뒤 범인을 지목하세요.</Text>
            <Button style={{ marginTop: space.md }} label="범인 지목하러 가기" onPress={() => router.navigate('/(tabs)/accuse')} />
          </>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.map },
  topBar: { position: 'absolute', left: 0, right: 0, top: 0, flexDirection: 'row', gap: space.sm, padding: space.md },
  pill: {
    backgroundColor: colors.surface + 'EE',
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.border,
    paddingHorizontal: 14,
    paddingVertical: 8,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  pillLabel: { color: colors.textDim, fontSize: 12, fontWeight: '600' },
  pillValue: { color: colors.text, fontSize: 16, fontWeight: '800', fontVariant: ['tabular-nums'] },
  sheet: {
    backgroundColor: colors.surface,
    borderTopLeftRadius: radius.lg,
    borderTopRightRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    padding: space.lg,
    gap: 2,
  },
  sheetHead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: space.sm },
  dev: {
    position: 'absolute',
    top: 110,
    right: space.md,
    left: space.md,
    backgroundColor: colors.surface,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.accent,
    padding: space.md,
    gap: space.sm,
  },
});
