import type { Theme } from '@/api/types';

/** 새 사건 만들기에서 고를 수 있는 사건 테마. 서버는 고른 것 중 하나로 사건을 만듭니다. */
export const THEMES: { id: Theme; label: string; desc: string }[] = [
  { id: 'theft', label: '도난', desc: '사라진 물건의 행방' },
  { id: 'missing', label: '실종', desc: '사라진 사람·반려동물' },
  { id: 'fraud', label: '사기', desc: '가짜 영수증, 바꿔치기' },
  { id: 'threat', label: '협박 편지', desc: '익명 편지의 발신인' },
  { id: 'vandalism', label: '훼손', desc: '낙서·기물 파손의 범인' },
  { id: 'murder', label: '살인', desc: '어두운 사건 (15세 이상)' },
];

export const themeLabel = (id: Theme) => THEMES.find((t) => t.id === id)?.label ?? id;
