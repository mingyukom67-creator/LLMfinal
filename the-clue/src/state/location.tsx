import * as Location from 'expo-location';
import { Accelerometer } from 'expo-sensors';
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Platform } from 'react-native';
import type { LatLng } from '@/api/types';

// 보행 안전: GPS 속도와 가속도 흔들림으로 "걷는 중/차량 이동 중"을 감지해 화면을 잠급니다.
const MOVE_SPEED = 1.0; // m/s. 보통 걸음 ≈ 1.3m/s
const STILL_SPEED = 0.5;
const ACCEL_VAR_MOVING = 0.04; // 가속도 크기 분산(g²). 걸을 때 0.1 이상, 손에 들고 서 있을 때 0.01 미만
const UNLOCK_AFTER_MS = 3000;

interface LocationState {
  /** 시뮬레이션 위치가 있으면 그것, 없으면 GPS */
  position: LatLng | null;
  gpsPosition: LatLng | null;
  permission: 'granted' | 'denied' | 'undetermined';
  requestPermission(): Promise<boolean>;
  /** 개발·시연용 위치 덮어쓰기 */
  simulated: LatLng | null;
  setSimulated(p: LatLng | null): void;
  /** 이동 감지 잠금 */
  moving: boolean;
  speed: number | null;
  simulateMoving: boolean;
  setSimulateMoving(v: boolean): void;
}

const Ctx = createContext<LocationState | null>(null);

export function LocationProvider({ children }: { children: ReactNode }) {
  const [permission, setPermission] = useState<LocationState['permission']>('undetermined');
  const [gpsPosition, setGps] = useState<LatLng | null>(null);
  const [speed, setSpeed] = useState<number | null>(null);
  const [simulated, setSimulated] = useState<LatLng | null>(null);
  const [simulateMoving, setSimulateMoving] = useState(false);
  const [sensorMoving, setSensorMoving] = useState(false);

  useEffect(() => {
    Location.getForegroundPermissionsAsync()
      .then((r) => setPermission(r.granted ? 'granted' : r.canAskAgain ? 'undetermined' : 'denied'))
      .catch(() => {});
  }, []);

  const requestPermission = useCallback(async () => {
    try {
      const r = await Location.requestForegroundPermissionsAsync();
      setPermission(r.granted ? 'granted' : 'denied');
      return r.granted;
    } catch {
      setPermission('denied');
      return false;
    }
  }, []);

  // GPS 구독
  useEffect(() => {
    if (permission !== 'granted') return;
    let sub: Location.LocationSubscription | null = null;
    let cancelled = false;
    Location.watchPositionAsync(
      { accuracy: Location.Accuracy.High, timeInterval: 1000, distanceInterval: 2 },
      (loc) => {
        setGps({ lat: loc.coords.latitude, lng: loc.coords.longitude });
        const s = loc.coords.speed;
        setSpeed(s != null && s >= 0 ? s : null);
      },
    )
      .then((s) => {
        if (cancelled) s.remove();
        else sub = s;
      })
      .catch(() => {});
    return () => {
      cancelled = true;
      sub?.remove();
    };
  }, [permission]);

  // 가속도 구독(웹 제외)
  const samples = useRef<number[]>([]);
  useEffect(() => {
    if (Platform.OS === 'web') return;
    Accelerometer.setUpdateInterval(100);
    const sub = Accelerometer.addListener(({ x, y, z }) => {
      const buf = samples.current;
      buf.push(Math.sqrt(x * x + y * y + z * z));
      if (buf.length > 20) buf.shift();
      if (buf.length === 20) {
        const mean = buf.reduce((a, b) => a + b, 0) / buf.length;
        const variance = buf.reduce((a, b) => a + (b - mean) ** 2, 0) / buf.length;
        setSensorMoving(variance > ACCEL_VAR_MOVING);
      }
    });
    return () => sub.remove();
  }, []);

  // 잠금 판정: 움직임이 감지되면 즉시 잠그고, 3초 동안 멈춰 있어야 풀립니다.
  const rawMoving = simulateMoving || (speed != null && speed >= MOVE_SPEED) || sensorMoving;
  const rawStill = !simulateMoving && (speed == null || speed < STILL_SPEED) && !sensorMoving;
  const [lingering, setLingering] = useState(false);
  useEffect(() => {
    if (rawMoving) {
      const t = setTimeout(() => setLingering(true), 0);
      return () => clearTimeout(t);
    }
    if (rawStill) {
      const t = setTimeout(() => setLingering(false), UNLOCK_AFTER_MS);
      return () => clearTimeout(t);
    }
  }, [rawMoving, rawStill]);
  const moving = rawMoving || lingering;

  const value = useMemo<LocationState>(
    () => ({
      position: simulated ?? gpsPosition,
      gpsPosition,
      permission,
      requestPermission,
      simulated,
      setSimulated,
      moving,
      speed,
      simulateMoving,
      setSimulateMoving,
    }),
    [simulated, gpsPosition, permission, requestPermission, moving, speed, simulateMoving],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLocation() {
  const s = useContext(Ctx);
  if (!s) throw new Error('LocationProvider 가 필요합니다');
  return s;
}
