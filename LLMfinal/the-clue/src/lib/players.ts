// 인원에 따라 달라지는 게임 규칙. 서버(server/free_model)도 같은 값을 씁니다.
export const PLAYERS_MIN = 4;
export const PLAYERS_MAX = 7;
export const PLAYER_OPTIONS = [4, 5, 6, 7] as const;
export type Players = (typeof PLAYER_OPTIONS)[number];

/** 질문 횟수: 4명 15회, 1명 늘 때마다 2회씩 추가 (4→15, 5→17, 6→19, 7→21) */
export const questionsFor = (players: number) => 15 + Math.max(0, players - PLAYERS_MIN) * 2;

/** 용의자 수 = 인원 수 (4명이면 용의자 4명, 7명이면 7명) */
export const suspectsFor = (players: number) => Math.min(PLAYERS_MAX, Math.max(PLAYERS_MIN, players));

/** 심문 차례: 질문할 때마다 탐정 1 → 2 → … 순서로 기기를 넘깁니다 */
export const turnOf = (questionsUsed: number, players: number) => (questionsUsed % Math.max(1, players)) + 1;
