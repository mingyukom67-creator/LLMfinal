import { createContext, ReactNode, useCallback, useContext, useMemo, useState } from 'react';
import { api } from '@/api/client';

interface Session {
  userId: string | null;
  gameId: string | null;
  consented: boolean;
  /** 수첩 탭 배지에 쓰는 새 단서 수 */
  newClues: number;
  bumpNewClues(): void;
  clearNewClues(): void;
  setUser(userId: string, token: string): void;
  setConsented(v: boolean): void;
  setGameId(id: string | null): void;
}

const Ctx = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [userId, setUserId] = useState<string | null>(null);
  const [gameId, setGameId] = useState<string | null>(null);
  const [consented, setConsented] = useState(false);
  const [newClues, setNewClues] = useState(0);
  const bumpNewClues = useCallback(() => setNewClues((n) => n + 1), []);
  const clearNewClues = useCallback(() => setNewClues(0), []);

  const setUser = useCallback((id: string, token: string) => {
    api.setToken(token);
    setUserId(id);
  }, []);

  const value = useMemo(
    () => ({ userId, gameId, consented, newClues, bumpNewClues, clearNewClues, setUser, setConsented, setGameId }),
    [userId, gameId, consented, newClues, bumpNewClues, clearNewClues, setUser],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession() {
  const s = useContext(Ctx);
  if (!s) throw new Error('SessionProvider 가 필요합니다');
  return s;
}

/** 게임 화면에서 쓰는 현재 게임 id. 없으면 시작 화면으로 보냅니다. */
export function useGameId(): string {
  const { gameId } = useSession();
  return gameId ?? '';
}
