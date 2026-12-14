// 개발 명세 "API 명세" 표의 요청·응답 형태를 그대로 옮긴 타입입니다.
// 서버(FastAPI)가 생기면 이 타입을 기준으로 맞추면 됩니다.

export type GameStatus = 'generating' | 'ready' | 'failed' | 'playing' | 'finished';
export type Difficulty = 1 | 2 | 3;
export type ConsentType = 'location' | 'camera';
/** 사건 생성 모델 등급. free = Llama + MuSR 추리 구조, paid = 고급 모델 */
export type Tier = 'free' | 'paid';
export type Theme = 'theft' | 'missing' | 'fraud' | 'threat' | 'vandalism' | 'murder';

export interface LatLng {
  lat: number;
  lng: number;
}

// POST /users
export interface CreateUserReq {
  device_id: string;
}
export interface CreateUserRes {
  user_id: string;
  token: string;
}

// POST /auth/login — 아이디·비밀번호 로그인. 지금은 관리자(role=admin)만 앱을 쓸 수 있습니다.
export type Role = 'admin' | 'user';
export interface LoginReq {
  username: string;
  password: string;
}
export interface LoginRes {
  user_id: string;
  token: string;
  role: Role;
  name: string;
}
// GET /auth/me
export type MeRes = Omit<LoginRes, 'token'>;

// POST /consents
export interface ConsentReq {
  type: ConsentType;
  version: string;
}

// POST /games
export interface CreateGameReq extends LatLng {
  players: number;
  duration_min: 40 | 60;
  difficulty: Difficulty;
  radius_m: 500 | 1000;
  /** 고른 테마(앱은 하나만 보냅니다. 예전 서버와 맞추려고 배열 형태 유지) */
  themes: Theme[];
  /** 테마 안의 사건 번호. 0 = 무작위, 1~10 = 미리 만든 사건 틀(클수록 어려움) */
  case_no?: number;
  tier: Tier;
  /** 관리자 테스트: 미리 만든 사건으로 바로 시작(AI 생성 없음) */
  test?: boolean;
}
export interface CreateGameRes {
  game_id: string;
  status: 'generating' | 'ready';
}
// GET /test-cases — 테마별로 미리 만들어 둔 테스트 사건 번호
export interface TestCasesRes {
  available: Partial<Record<Theme, number[]>>;
}

// GET /games/{id}/status
export interface GameStatusRes {
  status: GameStatus;
  /** 이 사건 앞에서 만들어지고 있거나 기다리는 사건 수(0 이면 지금 만드는 중) */
  queue_ahead?: number;
  /** 1~6, 사건 생성 파이프라인 단계 */
  step: number;
  /** 0~100 */
  progress: number;
  prologue: string | null;
  /** failed 일 때 사유(앱에 보여줄 문장) */
  error?: string | null;
}

// GET /games/{id}
export interface PublicSuspect {
  id: string;
  name: string;
  role: string;
  first_line: string;
}
export interface GameBriefingRes {
  title: string;
  summary: string;
  /** 실제로 만들어진 사건의 테마 */
  theme: Theme;
  suspects: PublicSuspect[];
  duration_min: number;
  players: number;
  questions_max: number;
}

// GET /games/{id}/map
export interface MapPlace {
  id: string;
  /** 모든 단서 장소는 처음부터 열려 있어 순서 없이 갈 수 있어요. locked는 예전 서버 호환용 */
  lat: number;
  lng: number;
  status: 'open' | 'locked';
  order?: number;
  /** 상호·카테고리는 카카오 로컬에서 실시간 조회한 표시용 정보 */
  name?: string;
  category?: string;
  verified?: boolean;
}
export interface MapRes {
  center: LatLng;
  radius_m: number;
  places: MapPlace[];
  /** 목표 장소: 플레이어가 고른 장소(target), 없으면 아직 인증하지 않은 가장 가까운 장소 */
  next_place: MapPlace | null;
  /** 현재 위치 → 목표 장소 도보 경로 */
  route: LatLng[];
  route_minutes: number | null;
  remaining_sec: number;
}

// POST /games/{id}/verify
export interface VerifyReq extends LatLng {
  place_id: string;
  /** base64 또는 파일 uri. 글자 인증이면 비움 */
  photo?: string;
  text?: string;
  /** 관리자 테스트: 사진 없이 인증 통과(반경 검사는 그대로) */
  skip_photo?: boolean;
}
export interface Clue {
  id: string;
  place_id: string;
  place_name?: string;
  text: string;
  unlocked_at: string | null;
  is_new?: boolean;
}
export interface VerifyRes {
  result: 'success' | 'fail';
  method: 'photo' | 'text' | 'skip';
  confidence: number;
  clue: Clue | null;
  /** 사진 실패 시 글자 입력 안내 */
  hint?: string;
}

// GET /games/{id}/notebook
export interface LockedClue {
  id: string;
  place_id: string;
  place_name?: string;
  requires: string[];
}
export interface TimelineEntry {
  time: string;
  text: string;
  source: 'clue' | 'statement';
}
export interface NotebookRes {
  clues: Clue[];
  locked: LockedClue[];
  timeline: TimelineEntry[];
  memo: string;
}

// POST /games/{id}/suspects/{sid}/messages
export interface SendMessageReq {
  text: string;
  evidence_clue_id?: string;
}
export interface SendMessageRes {
  reply: string;
  statement_changed: boolean;
  questions_left: number;
}
export interface ChatMessage {
  id: string;
  role: 'player' | 'npc' | 'system';
  text: string;
  evidence_clue_id?: string;
}
export interface SuspectThreadRes {
  suspect: PublicSuspect;
  messages: ChatMessage[];
  questions_left: number;
  questions_max: number;
  /** 심문 차례 표시용 */
  players: number;
}

// POST /games/{id}/accusation
export interface AccusationReq {
  suspect_id: string;
  clue_ids: [string, string];
}
export interface AccusationRes {
  correct: boolean;
  score: number;
}

// GET /games/{id}/result
export interface ResultRes {
  correct: boolean;
  solution: {
    culprit_id: string;
    culprit_name: string;
    key_clues: { id: string; text: string }[];
    explanation: string;
  };
  accused: { suspect_id: string; suspect_name: string; clue_ids: string[] };
  truth_timeline: { time: string; event: string; place_name?: string }[];
  stats: { score: number; elapsed_sec: number; questions_used: number; clues_found: number; clues_total: number };
  share_image_url: string | null;
  title: string;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
