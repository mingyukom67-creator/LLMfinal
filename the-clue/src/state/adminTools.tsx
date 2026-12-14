// 관리자 테스트 도구 스위치(이 기기에만 저장). 관리자 로그인일 때만 켜져요.
//  - teleport: 지도에서 단서 장소 앞으로 '위치 이동'(가짜 위치)을 쓸 수 있게
//  - skipPhoto: 현장 인증 화면에서 사진 없이 바로 인증 통과
import * as SecureStore from 'expo-secure-store';
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { Platform } from 'react-native';
import { useAuth } from '@/state/auth';
import { useLocation } from '@/state/location';

const KEY = 'theclue.admin.tools';
type Saved = { teleport: boolean; skipPhoto: boolean };
const OFF: Saved = { teleport: false, skipPhoto: false };

const storage = {
  async get(): Promise<string | null> {
    if (Platform.OS === 'web') return globalThis.localStorage?.getItem(KEY) ?? null;
    return SecureStore.getItemAsync(KEY);
  },
  async set(v: string) {
    if (Platform.OS === 'web') globalThis.localStorage?.setItem(KEY, v);
    else await SecureStore.setItemAsync(KEY, v);
  },
};

interface AdminTools extends Saved {
  setTeleport(v: boolean): void;
  setSkipPhoto(v: boolean): void;
}

const Ctx = createContext<AdminTools | null>(null);

export function AdminToolsProvider({ children }: { children: ReactNode }) {
  const { isAdmin } = useAuth();
  const { setSimulated } = useLocation();
  const [saved, setSaved] = useState<Saved>(OFF);

  useEffect(() => {
    storage
      .get()
      .then((s) => s && setSaved({ ...OFF, ...JSON.parse(s) }))
      .catch(() => {});
  }, []);

  const update = useCallback((patch: Partial<Saved>) => {
    setSaved((prev) => {
      const next = { ...prev, ...patch };
      storage.set(JSON.stringify(next)).catch(() => {});
      return next;
    });
  }, []);

  const teleport = isAdmin && saved.teleport;
  const skipPhoto = isAdmin && saved.skipPhoto;

  // 위치 이동을 끄면 가짜 위치도 풀고 실제 GPS로 돌아가요.
  useEffect(() => {
    if (!teleport) setSimulated(null);
  }, [teleport, setSimulated]);

  const value = useMemo<AdminTools>(
    () => ({
      teleport,
      skipPhoto,
      setTeleport: (v) => update({ teleport: v }),
      setSkipPhoto: (v) => update({ skipPhoto: v }),
    }),
    [teleport, skipPhoto, update],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAdminTools() {
  const s = useContext(Ctx);
  if (!s) throw new Error('AdminToolsProvider 가 필요합니다');
  return s;
}
