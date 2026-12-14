// 서버 없이 화면을 돌려보기 위한 목 API.
// 명세의 사건 JSON 예시(은행나무 정자 앞 자전거 도난)를 바탕으로 한 판을 만들어 둡니다.
// 정답(범인·핵심 단서)은 결과 API 전까지 어떤 응답에도 넣지 않는 규칙을 그대로 지킵니다.

import { distanceM, offsetM } from '@/lib/geo';
import { questionBonusFor, suspectsForCase } from '@/lib/caseTemplates';
import { questionsFor } from '@/lib/players';
import type { Api } from './client';
import {
  ApiError,
  ChatMessage,
  Clue,
  CreateGameReq,
  LatLng,
  MapPlace,
  PublicSuspect,
  Theme,
  TimelineEntry,
} from './types';

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const jitter = (base: number) => base + Math.random() * base * 0.6;

const STEP_SEC = 3; // 생성 단계 1개당 걸리는 시간(목). 실제 서버는 전체 2분 안팎
const VERIFY_RADIUS_M = 50;

// ── 사건 원본(서버의 case_json 에 해당) ─────────────────────────────

interface PlaceSeed {
  id: string;
  name: string;
  category: string;
  dx: number;
  dy: number;
  kind: 'clue' | 'crime';
  /** 사진 판정이 한 번 실패하는 장소(글자 인증 흐름 시연용) */
  photoFailsOnce?: boolean;
}

const PLACES: PlaceSeed[] = [
  { id: 'place_01', name: '한빛마트24', category: '편의점', dx: -480, dy: 330, kind: 'clue' },
  { id: 'place_02', name: '카페 모퉁이', category: '카페', dx: 220, dy: 560, kind: 'clue' },
  { id: 'place_03', name: '은행마을 관리사무소', category: '관리사무소', dx: 640, dy: -90, kind: 'clue', photoFailsOnce: true },
  { id: 'place_04', name: '은행나무 버스정류장', category: '정류장', dx: -260, dy: -520, kind: 'clue' },
  { id: 'place_05', name: '은행나무 정자', category: '관광명소', dx: 60, dy: 90, kind: 'crime' },
];

interface ClueSeed {
  id: string;
  place_id: string;
  text: string;
  time?: string;
  timelineText?: string;
  requires: string[];
}

const CLUES: ClueSeed[] = [
  {
    id: 'c1',
    place_id: 'place_01',
    text: '편의점 CCTV 확인 결과, 야간 점원 김태호는 21:00부터 22:00까지 계산대를 한 번도 떠나지 않았다.',
    time: '21:00',
    timelineText: '김태호, 22:00까지 편의점 계산대 근무 (CCTV)',
    requires: [],
  },
  {
    id: 'c2',
    place_id: 'place_02',
    text: '카페 마감 기록지: "마감 정리 21:00~21:40, 담당 이서연". 21시 퇴근했다는 말과 다르다.',
    time: '21:40',
    timelineText: '카페 마감 기록상 이서연 21:40까지 근무',
    requires: ['c1'],
  },
  {
    id: 'c3',
    place_id: 'place_03',
    text: '관리사무소 열쇠 대여 장부: 21:20 자전거 보관대 열쇠 대여, 서명 "이○연", 21:55 반납.',
    time: '21:20',
    timelineText: '누군가 보관대 열쇠 대여 (서명 "이○연"), 21:55 반납',
    requires: ['c2'],
  },
  {
    id: 'c4',
    place_id: 'place_04',
    text: '정류장 게시판의 순찰 일지 사본: 관리실 직원 최민석이 21:30~21:50 단지 순찰. 정자 앞을 지나갔다고 적혀 있다.',
    time: '21:30',
    timelineText: '최민석, 정자 앞 지나는 순찰 (21:30~21:50)',
    requires: ['c1'],
  },
  {
    id: 'c5',
    place_id: 'place_05',
    text: '보관대 옆 벤치 밑에 "카페 모퉁이" 스탬프 쿠폰 한 장이 떨어져 있다. 비에 젖지 않은 새것이다.',
    requires: ['c3'],
  },
];

const SUSPECTS: (PublicSuspect & { culprit: boolean })[] = [
  { id: 's1', name: '김태호', role: '편의점 야간 점원', first_line: '그 시간엔 계산대 지키고 있었어요. CCTV 보시면 압니다.', culprit: false },
  { id: 's2', name: '이서연', role: '카페 아르바이트생', first_line: '저는 21시에 퇴근하고 바로 집에 갔어요. 자전거요? 처음 들어요.', culprit: true },
  { id: 's3', name: '최민석', role: '아파트 관리실 직원', first_line: '보관대 열쇠는 관리실에 있지만, 아무한테나 빌려주진 않습니다.', culprit: false },
  // 인원 수만큼 앞에서부터 씁니다(4명 → s1~s4, 7명 → s1~s7)
  { id: 's4', name: '박지훈', role: '정류장 앞 붕어빵 노점 상인', first_line: '저는 노점 지키느라 정자 쪽은 쳐다볼 틈도 없었어요.', culprit: false },
  { id: 's5', name: '한유진', role: '자전거 동호회 총무', first_line: '박도윤 씨 자전거요? 동호회에서 다들 부러워했죠. 그렇다고 훔치진 않아요.', culprit: false },
  { id: 's6', name: '오성민', role: '배달 오토바이 기사', first_line: '그 시간엔 배달 콜 받느라 동네를 몇 바퀴 돌았어요.', culprit: false },
  { id: 's7', name: '정미란', role: '은행마을 부녀회장', first_line: '정자 앞 보관대는 제가 구청에 민원 넣어서 만든 거예요.', culprit: false },
];

const TITLE = '은행나무 정자 앞 자전거 도난';
const SUMMARY =
  '어젯밤 21시에서 22시 사이, 은행나무 정자 앞 자전거 보관대에서 주민 박도윤 씨의 빈티지 자전거가 사라졌습니다. 자물쇠는 부서지지 않은 채 열려 있었습니다. 동네를 돌며 단서를 모으고, 용의자들을 심문해 범인을 찾아내세요.';
const PROLOGUE =
  '"제 자전거가 없어졌어요. 보관대 자물쇠는 멀쩡한데요." 박도윤 씨의 신고 전화가 걸려온 건 밤 10시 10분. 은행잎이 수북한 정자 앞에는 빈 보관대만 덩그러니 남아 있었다.';

const SOLUTION = { culprit_id: 's2', key_clues: ['c2', 'c3'] };
const EXPLANATION =
  '이서연은 21시에 퇴근했다고 했지만 카페 마감 기록에는 21:40까지 남아 있었습니다. 그 사이 21:20에 관리사무소에서 지인 핑계로 보관대 열쇠를 빌렸고, 21:35쯤 자전거를 가져갔습니다. 박도윤 씨가 카페에 남긴 악성 리뷰 때문에 앙심을 품은 것이 동기였습니다.';
const TRUTH_TIMELINE = [
  { time: '21:00', event: '이서연, 카페 마감 정리 시작 (퇴근하지 않음)', place_id: 'place_02' },
  { time: '21:20', event: '이서연, 관리사무소에서 보관대 열쇠 대여', place_id: 'place_03' },
  { time: '21:30', event: '최민석, 순찰 중 정자 앞 통과 (이상 없음)', place_id: 'place_04' },
  { time: '21:35', event: '이서연, 보관대를 열고 자전거를 가져감. 쿠폰을 떨어뜨림', place_id: 'place_05' },
  { time: '21:40', event: '이서연, 카페로 돌아와 마감 마무리', place_id: 'place_02' },
  { time: '21:55', event: '이서연, 열쇠 반납', place_id: 'place_03' },
  { time: '22:10', event: '박도윤, 자전거 도난 신고', place_id: 'place_05' },
];

// ── 심문 대본(실서버에서는 LLM + 지식 카드) ────────────────────────────

type SuspectState = { stage: number; generic: number };

function npcReply(
  sid: string,
  text: string,
  evidence: string | undefined,
  st: SuspectState,
): { reply: string; changed: boolean } {
  const t = text.replace(/\s/g, '');
  const has = (...k: string[]) => k.some((w) => t.includes(w));

  if (evidence) {
    if (sid === 's2' && evidence === 'c2' && st.stage === 0) {
      st.stage = 1;
      return {
        reply: '…네, 맞아요. 21시 40분까지 카페에 있었어요. 마감을 늦게 한 걸 사장님이 알면 혼날까 봐 퇴근했다고 한 거예요. 그게 다예요.',
        changed: true,
      };
    }
    if (sid === 's2' && evidence === 'c3') {
      if (st.stage >= 1) {
        st.stage = 2;
        return {
          reply: '그 서명이요…? 친구 자전거를 꺼내 주려고 잠깐 빌린 거예요. 열쇠는 금방 돌려줬고요. 박도윤 씨 자전거랑은 상관없어요.',
          changed: true,
        };
      }
      return { reply: '이○연이 꼭 저라는 법은 없잖아요. 저는 21시에 퇴근했다니까요.', changed: false };
    }
    if (sid === 's2' && evidence === 'c5') {
      return { reply: '그 쿠폰은 손님들한테 하루에 수십 장씩 나눠줘요. 누구 거든 될 수 있죠.', changed: false };
    }
    if (sid === 's1' && evidence === 'c1') return { reply: '거봐요, CCTV에 다 나오잖아요. 저는 자리 비운 적 없어요.', changed: false };
    if (sid === 's3' && evidence === 'c4')
      return { reply: '순찰하면서 정자 앞을 지나간 건 맞아요. 21시 반쯤엔 자전거가 아직 있었던 것 같기도 하고… 확실하진 않아요.', changed: false };
    if (sid === 's3' && evidence === 'c3')
      return { reply: '장부에 적힌 그대로예요. 지인 자전거를 꺼내야 한다던 젊은 여자분이었는데, 앞치마를 두르고 있었어요.', changed: false };
    return { reply: '그게 저랑 무슨 상관인지 잘 모르겠네요.', changed: false };
  }

  const scripts: Record<string, { k: string[]; a: string }[]> = {
    s1: [
      { k: ['어디', '알리바이', '그시간', '뭐했', '몇시'], a: '21시부터 22시까지 계산대에 있었어요. 손님도 꽤 왔고요.' },
      { k: ['열쇠'], a: '보관대 열쇠요? 그건 관리실에서 관리하는 걸로 알아요.' },
      { k: ['자전거', '박도윤'], a: '박도윤 씨는 가끔 우유 사러 오세요. 그 빨간 자전거 타고요.' },
      { k: ['누구', '의심', '수상', '봤'], a: '21시 반쯤 앞치마 두른 사람이 정자 쪽으로 걸어가는 걸 유리창 너머로 본 것 같아요.' },
    ],
    s2: [
      { k: ['어디', '알리바이', '그시간', '뭐했', '몇시', '퇴근'], a: st.stage >= 1 ? '21시 40분까지는 카페에서 마감했어요. 그다음엔 바로 집에 갔고요.' : '21시에 퇴근했어요. 집까지 걸어서 10분이고요.' },
      { k: ['열쇠'], a: st.stage >= 2 ? '친구 부탁으로 잠깐 빌렸던 것뿐이에요.' : '관리실 열쇠요? 제가 그걸 왜 빌려요.' },
      { k: ['자전거', '박도윤'], a: '박도윤 씨요…? 카페 손님이었어요. 리뷰를 좀 심하게 쓰셔서 기억나요.' },
      { k: ['리뷰', '원한', '동기', '싫'], a: '리뷰 때문에 사장님한테 한 소리 듣긴 했죠. 그렇다고 제가 뭘 하겠어요.' },
      { k: ['쿠폰', '앞치마'], a: '카페 직원은 다 앞치마 입어요. 쿠폰도 다 똑같고요.' },
    ],
    s3: [
      { k: ['어디', '알리바이', '그시간', '뭐했', '몇시'], a: '21시 반부터 50분까지 단지 순찰을 돌았어요. 그 전후로는 관리실에 있었고요.' },
      { k: ['열쇠', '장부', '빌려'], a: '열쇠를 빌려 가면 장부에 이름과 시간을 꼭 적게 해요. 어젯밤에도 한 건 있었죠.' },
      { k: ['자전거', '박도윤'], a: '박도윤 씨 자전거는 보관대 맨 끝 칸에 늘 있었어요. 비싼 거라고 자랑하시더라고요.' },
      { k: ['누구', '의심', '수상', '봤'], a: '순찰할 땐 정자 쪽에 아무도 없었어요. 카페 불은 아직 켜져 있던데요.' },
    ],
    s4: [
      { k: ['어디', '알리바이', '그시간', '뭐했', '몇시'], a: '20시부터 22시 반까지 정류장 앞에서 붕어빵을 구웠어요. 단골들이 다 봤죠.' },
      { k: ['자전거', '박도윤'], a: '박도윤 씨요? 그 자전거 탐내는 사람이 많았죠. 저도 한번 타 보고 싶다고 한 적은 있어요.' },
      { k: ['누구', '의심', '수상', '봤'], a: '21시 반쯤 앞치마 두른 아가씨가 정자 쪽으로 서둘러 가는 걸 봤어요. 손에 열쇠 같은 걸 쥐고 있었고요.' },
      { k: ['열쇠'], a: '열쇠는 모르겠어요. 저는 반죽이랑 팥만 만지는 사람이에요.' },
    ],
    s5: [
      { k: ['어디', '알리바이', '그시간', '뭐했', '몇시'], a: '21시부터 동호회 단톡방에서 정모 공지 쓰고 있었어요. 집에서요. 메시지 시간 보시면 돼요.' },
      { k: ['자전거', '박도윤'], a: '그 빈티지 자전거, 중고로 팔면 꽤 받아요. 저한테 팔라고 한 적은 있어요. 거절당했지만요.' },
      { k: ['누구', '의심', '수상', '봤'], a: '저는 밖에 안 나가서 몰라요. 근데 카페 쪽 아르바이트생이 박도윤 씨 리뷰 때문에 화가 났다는 얘긴 들었어요.' },
    ],
    s6: [
      { k: ['어디', '알리바이', '그시간', '뭐했', '몇시'], a: '21시 10분, 21시 40분에 은행마을로 배달 두 건 갔어요. 앱 기록에 다 남아요.' },
      { k: ['자전거', '박도윤'], a: '정자 앞에 빨간 자전거 세워진 건 21시 10분엔 봤어요. 40분에 지날 땐 없었던 것 같고요.' },
      { k: ['누구', '의심', '수상', '봤'], a: '40분쯤 카페 앞을 지나는데 앞치마 입은 직원이 헐레벌떡 들어가더라고요.' },
    ],
    s7: [
      { k: ['어디', '알리바이', '그시간', '뭐했', '몇시'], a: '부녀회 회의가 21시 반에 끝나서 관리사무소에서 나왔어요.' },
      { k: ['열쇠', '장부', '빌려'], a: '회의 끝나고 나올 때 장부에 누가 서명하는 걸 봤어요. 젊은 여자였는데 얼굴은 못 봤네요.' },
      { k: ['자전거', '박도윤'], a: '박도윤 씨가 보관대 자리 맨날 독차지해서 민원이 들어왔었죠. 저도 한마디 했고요.' },
    ],
  };
  const hit = scripts[sid]?.find((s) => has(...s.k));
  if (hit) return { reply: hit.a, changed: false };
  const generic = [
    '글쎄요, 무슨 말씀이신지 잘 모르겠어요.',
    '그건 제가 아는 게 없네요. 다른 걸 물어보세요.',
    '시간이랑 장소를 콕 집어서 물어보시면 기억이 날지도요.',
  ];
  return { reply: generic[st.generic++ % generic.length], changed: false };
}

// ── 게임 상태(서버 DB 에 해당) ────────────────────────────────────────

interface MockGame {
  id: string;
  req: CreateGameReq;
  theme: Theme;
  createdAt: number;
  startedAt: number | null;
  endedAt: number | null;
  places: (PlaceSeed & LatLng)[];
  unlocked: Record<string, string>; // clue id → ISO time
  seen: Set<string>;
  photoAttempts: Record<string, number>;
  memo: string;
  threads: Record<string, ChatMessage[]>;
  suspectState: Record<string, SuspectState>;
  questionsUsed: number;
  questionsMax: number;
  suspects: (PublicSuspect & { culprit: boolean })[];
  statementTimeline: TimelineEntry[];
  accusation: { suspect_id: string; clue_ids: string[]; correct: boolean; score: number } | null;
}

export function createMockApi(): Api {
  const games = new Map<string, MockGame>();
  let seq = 0;
  const shouldFail = process.env.EXPO_PUBLIC_MOCK_FAIL === '1';

  const get = (id: string) => {
    const g = games.get(id);
    if (!g) throw new ApiError(404, '게임을 찾을 수 없어요');
    return g;
  };
  const clueOut = (g: MockGame, c: ClueSeed): Clue => ({
    id: c.id,
    place_id: c.place_id,
    place_name: g.places.find((p) => p.id === c.place_id)?.name,
    text: c.text,
    unlocked_at: g.unlocked[c.id] ?? null,
    is_new: !!g.unlocked[c.id] && !g.seen.has(c.id),
  });
  // 단서 장소는 순서 없이 자유롭게 방문해요. 목표는 고른 장소, 없으면 아직 인증하지 않은 가장 가까운 장소.
  const nextPlace = (g: MockGame, from: { lat: number; lng: number }, target?: string) => {
    const todo = g.places.filter((p) => !g.unlocked[CLUES.find((c) => c.place_id === p.id)!.id]);
    const picked = target ? todo.find((p) => p.id === target) : undefined;
    if (picked) return picked;
    return todo.sort((a, b) => distanceM(from, a) - distanceM(from, b))[0] ?? null;
  };
  const remaining = (g: MockGame) =>
    g.startedAt == null ? g.req.duration_min * 60 : g.req.duration_min * 60 - ((g.endedAt ?? Date.now()) - g.startedAt) / 1000;

  // 목 모드 전용 관리자 계정(개발용). 실제 서버는 server/api 의 ADMIN_USERNAME·ADMIN_PASSWORD_HASH 를 씁니다.
  const MOCK_ADMIN_ID = process.env.EXPO_PUBLIC_MOCK_ADMIN_ID ?? 'admin';
  const MOCK_ADMIN_PASSWORD = process.env.EXPO_PUBLIC_MOCK_ADMIN_PASSWORD ?? 'theclue-dev';
  const MOCK_PLAYER_ID = 'player';
  let token: string | null = null;
  const admin = { user_id: 'u_admin', role: 'admin' as const, name: '관리자' };

  return {
    setToken(t) {
      token = t;
    },

    async login({ username, password }) {
      await sleep(jitter(300));
      const id = username.trim();
      if (id === MOCK_ADMIN_ID && password === MOCK_ADMIN_PASSWORD) return { ...admin, token: 'mock-admin-token' };
      // 일반 사용자 계정 흉내: 비밀번호는 맞아도 지금은 관리자만 들어올 수 있습니다.
      if (id === MOCK_PLAYER_ID && password === MOCK_ADMIN_PASSWORD) throw new ApiError(403, '지금은 관리자만 이용할 수 있어요');
      throw new ApiError(401, '아이디 또는 비밀번호가 맞지 않아요');
    },

    async me() {
      await sleep(jitter(100));
      if (token !== 'mock-admin-token') throw new ApiError(401, '다시 로그인해 주세요');
      return admin;
    },

    async createUser({ device_id }) {
      await sleep(jitter(300));
      return { user_id: `u_${device_id.slice(0, 6)}`, token: `mock-token-${device_id}` };
    },

    async createConsent() {
      await sleep(jitter(150));
    },

    async createGame(req) {
      await sleep(jitter(500));
      if (!req.themes?.length) throw new ApiError(422, '테마를 하나 이상 골라 주세요');
      const id = `g${++seq}`;
      const center = { lat: req.lat, lng: req.lng };
      const scale = req.radius_m === 500 ? 0.55 : 1;
      if (req.players < 4 || req.players > 7) throw new ApiError(422, '인원은 4~7명이에요');
      const suspects = SUSPECTS.slice(0, Math.min(SUSPECTS.length, suspectsForCase(req.case_no ?? 0)));
      games.set(id, {
        id,
        req,
        suspects,
        questionsMax: Math.max(8, questionsFor(req.players) + questionBonusFor(req.case_no ?? 0)),
        // 목에는 사건이 1개뿐이라 내용은 같고, 테마 표시만 고른 것 중 하나로 정합니다(도난이 있으면 도난)
        theme: req.themes.includes('theft') ? 'theft' : req.themes[Math.floor(Math.random() * req.themes.length)] ?? 'theft',
        createdAt: Date.now(),
        startedAt: null,
        endedAt: null,
        places: PLACES.map((p) => ({ ...p, ...offsetM(center, p.dx * scale, p.dy * scale) })),
        unlocked: {},
        seen: new Set(),
        photoAttempts: {},
        memo: '',
        threads: Object.fromEntries(
          suspects.map((s) => [s.id, [{ id: `${s.id}-0`, role: 'npc' as const, text: s.first_line }]]),
        ),
        suspectState: Object.fromEntries(suspects.map((s) => [s.id, { stage: 0, generic: 0 }])),
        questionsUsed: 0,
        statementTimeline: [],
        accusation: null,
      });
      return { game_id: id, status: 'generating' };
    },

    async cancelGame() {
      await sleep(jitter(80));
    },

    async listTestCases() {
      await sleep(jitter(80));
      const all = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
      return { available: { theft: all, missing: all, fraud: all, threat: all, vandalism: all, murder: all } };
    },

    async getStatus(id) {
      await sleep(jitter(120));
      const g = get(id);
      const elapsed = (Date.now() - g.createdAt) / 1000;
      const total = STEP_SEC * 6;
      if (shouldFail && elapsed > STEP_SEC * 4) {
        return { status: 'failed', step: 4, progress: 66, prologue: null, error: '이 동네에서 모순 없는 사건을 3번 안에 만들지 못했어요. 반경이나 위치를 바꿔 다시 시도해 주세요.' };
      }
      const step = Math.min(6, Math.floor(elapsed / STEP_SEC) + 1);
      const done = elapsed >= total;
      return {
        status: done ? 'ready' : 'generating',
        step: done ? 6 : step,
        progress: done ? 100 : Math.min(99, Math.round((elapsed / total) * 100)),
        prologue: step >= 3 || done ? PROLOGUE : null,
      };
    },

    async getGame(id) {
      await sleep(jitter(250));
      const g = get(id);
      return {
        title: TITLE,
        summary: SUMMARY,
        theme: g.theme,
        suspects: g.suspects.map(({ culprit: _c, ...s }) => s),
        duration_min: g.req.duration_min,
        players: g.req.players,
        questions_max: g.questionsMax,
      };
    },

    async getMap(id, here, target) {
      await sleep(jitter(200));
      const g = get(id);
      if (g.startedAt == null) g.startedAt = Date.now();
      const from = here ?? { lat: g.req.lat, lng: g.req.lng };
      const next = nextPlace(g, from, target);
      const places: MapPlace[] = g.places.map((p, i) => {
        const clue = CLUES.find((c) => c.place_id === p.id)!;
        const verified = !!g.unlocked[clue.id];
        return { id: p.id, lat: p.lat, lng: p.lng, status: 'open', order: i + 1, name: p.name, category: p.category, verified };
      });
      const nextOut = next ? places.find((p) => p.id === next.id)! : null;
      const route = next ? [from, { lat: from.lat, lng: next.lng }, { lat: next.lat, lng: next.lng }] : [];
      const routeM = next ? distanceM(route[0], route[1]) + distanceM(route[1], route[2]) : 0;
      return {
        center: { lat: g.req.lat, lng: g.req.lng },
        radius_m: g.req.radius_m,
        places,
        next_place: nextOut,
        route,
        route_minutes: next ? Math.max(1, Math.round(routeM / 70)) : null,
        remaining_sec: Math.max(0, Math.round(remaining(g))),
      };
    },

    async verify(id, body) {
      await sleep(jitter(body.text ? 500 : 1100));
      const g = get(id);
      const place = g.places.find((p) => p.id === body.place_id);
      if (!place) throw new ApiError(404, '장소를 찾을 수 없어요');
      const d = distanceM(body, place);
      if (d > VERIFY_RADIUS_M) throw new ApiError(422, `단서 장소 반경 50m 밖이에요 (현재 ${Math.round(d)}m)`);
      const clue = CLUES.find((c) => c.place_id === place.id)!;
      if (body.skip_photo) {
        if (!g.unlocked[clue.id]) g.unlocked[clue.id] = new Date().toISOString();
        return { result: 'success', method: 'skip', confidence: 1, clue: clueOut(g, clue) };
      }

      let ok: boolean;
      let confidence: number;
      if (body.text != null) {
        const norm = (s: string) => s.replace(/\s/g, '').toLowerCase();
        const input = norm(body.text);
        ok = input.length >= 2 && (norm(place.name).includes(input) || input.includes(norm(place.name)));
        confidence = ok ? 1 : 0;
      } else {
        const attempts = (g.photoAttempts[place.id] = (g.photoAttempts[place.id] ?? 0) + 1);
        ok = !(place.photoFailsOnce && attempts === 1);
        confidence = ok ? 0.86 + Math.random() * 0.1 : 0.31;
      }
      if (!ok) {
        return {
          result: 'fail',
          method: body.text != null ? 'text' : 'photo',
          confidence,
          clue: null,
          hint: body.text != null ? '간판 글자와 달라요. 띄어쓰기 없이 다시 입력해 보세요.' : `사진에서 '${place.name}' 간판을 찾지 못했어요. 다시 찍거나 간판 글자를 직접 입력해 주세요.`,
        };
      }
      if (!g.unlocked[clue.id]) g.unlocked[clue.id] = new Date().toISOString();
      return { result: 'success', method: body.text != null ? 'text' : 'photo', confidence, clue: clueOut(g, clue) };
    },

    async getNotebook(id) {
      await sleep(jitter(200));
      const g = get(id);
      const clues = CLUES.filter((c) => g.unlocked[c.id])
        .sort((a, b) => g.unlocked[b.id].localeCompare(g.unlocked[a.id]))
        .map((c) => clueOut(g, c));
      const locked = CLUES.filter((c) => !g.unlocked[c.id]).map((c) => ({
        id: c.id,
        place_id: c.place_id,
        place_name: g.places.find((p) => p.id === c.place_id)?.name,
        requires: c.requires,
      }));
      const timeline: TimelineEntry[] = [
        ...CLUES.filter((c) => g.unlocked[c.id] && c.time).map((c) => ({ time: c.time!, text: c.timelineText!, source: 'clue' as const })),
        ...g.statementTimeline,
      ].sort((a, b) => a.time.localeCompare(b.time));
      clues.forEach((c) => g.seen.add(c.id));
      return { clues, locked, timeline, memo: g.memo };
    },

    async putMemo(id, text) {
      await sleep(jitter(150));
      get(id).memo = text;
    },

    async getThread(id, sid) {
      await sleep(jitter(150));
      const g = get(id);
      const s = g.suspects.find((x) => x.id === sid);
      if (!s) throw new ApiError(404, '용의자를 찾을 수 없어요');
      const { culprit: _c, ...pub } = s;
      return { suspect: pub, messages: g.threads[sid], questions_left: g.questionsMax - g.questionsUsed, questions_max: g.questionsMax, players: g.req.players };
    },

    async sendMessage(id, sid, body) {
      const g = get(id);
      if (!g.suspects.some((s) => s.id === sid)) throw new ApiError(404, '용의자를 찾을 수 없어요');
      if (g.questionsUsed >= g.questionsMax) throw new ApiError(429, `질문 ${g.questionsMax}회를 모두 썼어요`);
      if (body.evidence_clue_id && !g.unlocked[body.evidence_clue_id]) throw new ApiError(422, '아직 찾지 못한 단서예요');
      await sleep(jitter(900));
      g.questionsUsed += 1;
      const thread = g.threads[sid];
      thread.push({ id: `${sid}-${thread.length}`, role: 'player', text: body.text, evidence_clue_id: body.evidence_clue_id });
      const { reply, changed } = npcReply(sid, body.text, body.evidence_clue_id, g.suspectState[sid]);
      thread.push({ id: `${sid}-${thread.length}`, role: 'npc', text: reply });
      if (changed) {
        const name = g.suspects.find((s) => s.id === sid)!.name;
        thread.push({ id: `${sid}-${thread.length}`, role: 'system', text: `${name}의 진술이 바뀌었습니다. 수첩 타임라인에 기록했어요.` });
        g.statementTimeline.push({
          time: sid === 's2' && g.suspectState[sid].stage === 1 ? '21:40' : '21:20',
          text: `${name} 진술 변경: ${reply.slice(0, 40)}…`,
          source: 'statement',
        });
      }
      return { reply, statement_changed: changed, questions_left: g.questionsMax - g.questionsUsed };
    },

    async accuse(id, body) {
      await sleep(jitter(800));
      const g = get(id);
      if (g.accusation) throw new ApiError(409, '지목은 한 번만 할 수 있어요');
      const correct = body.suspect_id === SOLUTION.culprit_id;
      const matched = body.clue_ids.filter((c) => SOLUTION.key_clues.includes(c)).length;
      const rem = Math.max(0, remaining(g));
      const timeBonus = Math.round((rem / (g.req.duration_min * 60)) * 150);
      const qBonus = Math.round(((g.questionsMax - g.questionsUsed) / g.questionsMax) * 100);
      const score = correct ? Math.min(1000, 500 + matched * 125 + timeBonus + qBonus) : matched * 50;
      g.accusation = { ...body, correct, score };
      g.endedAt = Date.now();
      return { correct, score };
    },

    async getResult(id) {
      await sleep(jitter(300));
      const g = get(id);
      if (!g.accusation) throw new ApiError(403, '범인을 지목한 뒤에 결과를 볼 수 있어요');
      const culprit = SUSPECTS.find((s) => s.id === SOLUTION.culprit_id)!;
      const accused = g.suspects.find((s) => s.id === g.accusation!.suspect_id) ?? { id: 'none', name: '범인 없음' };
      return {
        title: TITLE,
        correct: g.accusation.correct,
        solution: {
          culprit_id: culprit.id,
          culprit_name: culprit.name,
          key_clues: SOLUTION.key_clues.map((cid) => ({ id: cid, text: CLUES.find((c) => c.id === cid)!.text })),
          explanation: EXPLANATION,
        },
        accused: { suspect_id: accused.id, suspect_name: accused.name, clue_ids: g.accusation.clue_ids },
        truth_timeline: TRUTH_TIMELINE.map((t) => ({ time: t.time, event: t.event, place_name: g.places.find((p) => p.id === t.place_id)?.name })),
        stats: {
          score: g.accusation.score,
          elapsed_sec: Math.round(((g.endedAt ?? Date.now()) - (g.startedAt ?? g.createdAt)) / 1000),
          questions_used: g.questionsUsed,
          clues_found: Object.keys(g.unlocked).length,
          clues_total: CLUES.length,
        },
        share_image_url: null,
      };
    },
  };
}
