// 지도 SDK(카카오맵 등)를 붙이기 전까지 쓰는 가벼운 도식 지도.
// 중심 좌표 기준 미터 좌표로 투영해 반경 원·단서 핀·현재 위치·도보 경로를 그립니다.
// 실제 지도로 바꿀 때는 같은 props 를 받는 컴포넌트로 교체하면 됩니다.
import { useMemo, useState } from 'react';
import { LayoutChangeEvent, Pressable, StyleSheet, Text, View } from 'react-native';
import type { LatLng } from '@/api/types';
import type { MapViewProps } from './kakao/types';
import { toLocalM } from '@/lib/geo';
import { colors } from '@/theme';

type Props = MapViewProps;

// 가짜 도로망(고정 시드)
const ROADS = (() => {
  let s = 7;
  const rnd = () => ((s = (s * 9301 + 49297) % 233280) / 233280);
  const out: { horizontal: boolean; pos: number; w: number }[] = [];
  for (let i = 0; i < 9; i++) out.push({ horizontal: true, pos: 0.06 + i * 0.11 + rnd() * 0.04, w: rnd() > 0.75 ? 10 : 4 });
  for (let i = 0; i < 9; i++) out.push({ horizontal: false, pos: 0.05 + i * 0.11 + rnd() * 0.05, w: rnd() > 0.75 ? 10 : 4 });
  return out;
})();

export function MapCanvas({ center, radiusM, places = [], me, route = [], nextId, onPressPlace, height, showGrid = true }: Props) {
  const [size, setSize] = useState({ w: 0, h: 0 });
  const onLayout = (e: LayoutChangeEvent) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height });

  const { w, h } = size;
  const scale = w && h ? (Math.min(w, h) / 2 - 18) / radiusM : 0; // px per m
  const project = useMemo(
    () => (p: LatLng) => {
      const { x, y } = toLocalM(center, p);
      return { x: w / 2 + x * scale, y: h / 2 - y * scale };
    },
    [center, w, h, scale],
  );

  const routeDots = useMemo(() => {
    if (!scale || route.length < 2) return [];
    const dots: { x: number; y: number }[] = [];
    for (let i = 0; i < route.length - 1; i++) {
      const a = project(route[i]);
      const b = project(route[i + 1]);
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      const n = Math.max(1, Math.floor(len / 9));
      for (let k = 0; k < n; k++) dots.push({ x: a.x + ((b.x - a.x) * k) / n, y: a.y + ((b.y - a.y) * k) / n });
    }
    return dots;
  }, [route, project, scale]);

  const r = radiusM * scale;

  return (
    <View style={[styles.wrap, height ? { height } : { flex: 1 }]} onLayout={onLayout}>
      {showGrid &&
        ROADS.map((road, i) =>
          road.horizontal ? (
            <View key={i} style={[styles.road, { top: road.pos * h, left: 0, right: 0, height: road.w }]} />
          ) : (
            <View key={i} style={[styles.road, { left: road.pos * w, top: 0, bottom: 0, width: road.w }]} />
          ),
        )}

      {scale > 0 && (
        <>
          <View
            pointerEvents="none"
            style={[styles.radius, { width: r * 2, height: r * 2, borderRadius: r, left: w / 2 - r, top: h / 2 - r }]}
          />
          {routeDots.map((d, i) => (
            <View key={i} pointerEvents="none" style={[styles.routeDot, { left: d.x - 2.5, top: d.y - 2.5 }]} />
          ))}
          {places.map((p) => {
            const pt = project(p);
            const isNext = p.id === nextId;
            const locked = p.status === 'locked';
            const done = !!p.verified;
            const bg = locked ? colors.surfaceAlt : done ? colors.success : colors.accent;
            return (
              <Pressable
                key={p.id}
                onPress={onPressPlace ? () => onPressPlace(p) : undefined}
                style={[styles.pinWrap, { left: pt.x - 22, top: pt.y - 40 }]}
                accessibilityLabel={locked ? '잠긴 단서 장소' : `${p.name ?? '단서 장소'}${done ? ', 인증 완료' : ''}`}
              >
                {isNext ? <View style={styles.pulse} /> : null}
                <View style={[styles.pin, { backgroundColor: bg, borderColor: locked ? colors.border : '#0008' }]}>
                  <Text style={styles.pinText}>{locked ? '🔒' : done ? '✓' : '🔍'}</Text>
                </View>
                <View style={[styles.pinTail, { borderTopColor: bg }]} />
                {!locked && p.name ? (
                  <Text style={styles.pinLabel}>
                    {p.name}
                  </Text>
                ) : null}
              </Pressable>
            );
          })}
          {me ? (
            (() => {
              const pt = project(me);
              return (
                <View pointerEvents="none" style={[styles.meWrap, { left: pt.x - 14, top: pt.y - 14 }]}>
                  <View style={styles.meHalo} />
                  <View style={styles.meDot} />
                </View>
              );
            })()
          ) : null}
        </>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { backgroundColor: colors.map, overflow: 'hidden' },
  road: { position: 'absolute', backgroundColor: colors.mapRoad },
  radius: {
    position: 'absolute',
    borderWidth: 2,
    borderStyle: 'dashed',
    borderColor: colors.accent + '88',
    backgroundColor: colors.accent + '0D',
  },
  routeDot: { position: 'absolute', width: 5, height: 5, borderRadius: 3, backgroundColor: colors.info },
  pinWrap: { position: 'absolute', width: 44, alignItems: 'center' },
  pin: { width: 32, height: 32, borderRadius: 16, alignItems: 'center', justifyContent: 'center', borderWidth: 2 },
  pinText: { fontWeight: '900', color: '#1A1405', fontSize: 13 },
  pinTail: {
    width: 0,
    height: 0,
    borderLeftWidth: 6,
    borderRightWidth: 6,
    borderTopWidth: 8,
    borderLeftColor: 'transparent',
    borderRightColor: 'transparent',
    marginTop: -1,
  },
  pinLabel: {
    position: 'absolute',
    top: 42,
    left: -38,
    width: 120,
    textAlign: 'center',
    fontSize: 11,
    fontWeight: '700',
    color: colors.text,
    textShadowColor: '#000',
    textShadowRadius: 3,
  },
  pulse: {
    position: 'absolute',
    top: -8,
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: colors.accent + '33',
    borderWidth: 1,
    borderColor: colors.accent,
  },
  meWrap: { position: 'absolute', width: 28, height: 28, alignItems: 'center', justifyContent: 'center' },
  meHalo: { position: 'absolute', width: 28, height: 28, borderRadius: 14, backgroundColor: colors.info + '40' },
  meDot: { width: 14, height: 14, borderRadius: 7, backgroundColor: colors.info, borderWidth: 2, borderColor: '#fff' },
});
