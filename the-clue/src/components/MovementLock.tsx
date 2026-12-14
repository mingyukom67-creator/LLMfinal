import { useEffect, useState } from 'react';
import { Animated, StyleSheet, Text, View } from 'react-native';
import { useLocation } from '@/state/location';
import { colors, font, space } from '@/theme';
import { Button } from './ui';

/** 걷거나 차량 이동이 감지되면 모든 화면을 덮는 잠금 오버레이 */
export function MovementLock() {
  const { moving, speed, simulateMoving, setSimulateMoving } = useLocation();
  const [opacity] = useState(() => new Animated.Value(0));

  useEffect(() => {
    Animated.timing(opacity, { toValue: moving ? 1 : 0, duration: 220, useNativeDriver: true }).start();
  }, [moving, opacity]);

  if (!moving) return null;
  const kmh = speed != null ? speed * 3.6 : null;
  const inVehicle = kmh != null && kmh > 15;

  return (
    <Animated.View style={[StyleSheet.absoluteFill, styles.wrap, { opacity }]} accessibilityViewIsModal accessibilityLiveRegion="assertive">
      <View style={styles.iconCircle}>
        <Text style={{ fontSize: 44 }}>{inVehicle ? '🚗' : '🚶'}</Text>
      </View>
      <Text style={[font.title, { textAlign: 'center' }]}>{inVehicle ? '차량 이동이 감지됐어요' : '걷는 중에는 화면을 잠가요'}</Text>
      <Text style={[font.body, styles.desc]}>
        주변을 살피며 안전하게 이동하세요.{'\n'}멈춰 서면 3초 뒤 화면이 다시 열립니다.
      </Text>
      {kmh != null ? <Text style={font.small}>현재 속도 약 {kmh.toFixed(1)}km/h</Text> : null}
      <View style={styles.tips}>
        <Text style={font.small}>· 횡단보도와 골목에서는 휴대폰을 내려 두세요</Text>
        <Text style={font.small}>· 경로는 보행로만 안내합니다</Text>
      </View>
      {simulateMoving ? (
        <Button label="이동 시뮬레이션 끄기 (개발용)" variant="secondary" onPress={() => setSimulateMoving(false)} style={{ marginTop: space.xl }} />
      ) : null}
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    backgroundColor: 'rgba(8,10,18,0.97)',
    alignItems: 'center',
    justifyContent: 'center',
    padding: space.xl,
    gap: space.md,
    zIndex: 1000,
    elevation: 1000,
  },
  iconCircle: {
    width: 96,
    height: 96,
    borderRadius: 48,
    backgroundColor: colors.accentDim,
    borderWidth: 2,
    borderColor: colors.accent,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: space.md,
  },
  desc: { textAlign: 'center', color: colors.textDim },
  tips: { marginTop: space.lg, gap: 4, alignSelf: 'stretch', backgroundColor: colors.surface, padding: space.md, borderRadius: 12 },
});
