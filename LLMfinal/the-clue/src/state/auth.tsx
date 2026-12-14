import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api } from '@/api/client';
import { ApiError, MeRes } from '@/api/types';
import { tokenStore } from '@/lib/tokenStore';

interface Auth {
  /** 저장된 토큰을 확인하는 중이면 true */
  loading: boolean;
  user: MeRes | null;
  isAdmin: boolean;
  login(username: string, password: string): Promise<void>;
  logout(): Promise<void>;
}

const Ctx = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [loading, setLoading] = useState(true);
  const [user, setUser] = useState<MeRes | null>(null);

  // 앱을 다시 열면 저장된 토큰으로 로그인 상태를 되살립니다.
  useEffect(() => {
    let alive = true;
    (async () => {
      const saved = await tokenStore.get().catch(() => null);
      if (saved) {
        api.setToken(saved);
        try {
          const me = await api.me();
          if (alive && me.role === 'admin') setUser(me);
          else await tokenStore.clear();
        } catch {
          api.setToken(null);
          await tokenStore.clear().catch(() => null);
        }
      }
      if (alive) setLoading(false);
    })();
    return () => {
      alive = false;
    };
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const res = await api.login({ username, password });
    if (res.role !== 'admin') throw new ApiError(403, '지금은 관리자만 이용할 수 있어요');
    api.setToken(res.token);
    await tokenStore.set(res.token).catch(() => null);
    setUser({ user_id: res.user_id, role: res.role, name: res.name });
  }, []);

  const logout = useCallback(async () => {
    api.setToken(null);
    await tokenStore.clear().catch(() => null);
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ loading, user, isAdmin: user?.role === 'admin', login, logout }),
    [loading, user, login, logout],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const a = useContext(Ctx);
  if (!a) throw new Error('AuthProvider 가 필요합니다');
  return a;
}
