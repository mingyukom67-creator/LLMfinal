import type { Theme } from '@/api/types';

/** 테마별 미리 만든 사건 틀(1~10, 숫자가 클수록 어려움). 0은 무작위. 서버의 case_templates.json과 같은 순서입니다. */
export const CASE_TITLES: Record<Theme, string[]> = {
  theft: [
    "학교 앞 문구점 금고",
    "사라진 카페 금고",
    "헬스장 사물함 시계",
    "편의점 택배 보관함",
    "꽃집 화분 실종",
    "빵집 레시피 노트",
    "공원 벤치의 사라진 카메라",
    "세탁소의 사라진 드레스",
    "주민센터 기부함",
    "도서관 희귀본",
  ],
  missing: [
    "이삿날 사라진 고양이",
    "학원 버스를 놓친 아이",
    "사라진 택배 기사",
    "돌아오지 않은 강아지",
    "고양이 카페의 실종",
    "등산로의 실종자",
    "축제날 사라진 마스코트",
    "사라진 버스킹 가수",
    "사라진 할아버지",
    "앵무새는 어디로",
  ],
  fraud: [
    "가짜 영수증",
    "음식점 리뷰 조작",
    "중고 거래 사기",
    "가짜 쿠폰 북",
    "바꿔치기된 반지",
    "헬스장 회원권 사기",
    "가짜 기부 행사",
    "미술 학원 작품 바꿔치기",
    "보험금 노린 접촉 사고",
    "공동구매의 함정",
  ],
  threat: [
    "오려 붙인 협박 편지",
    "라디오 사연 협박",
    "빈 상자 협박",
    "학교 게시판의 익명 편지",
    "반복되는 문자 협박",
    "종이비행기 협박",
    "익명 메일 협박",
    "공원 관리소 협박",
    "두 개의 편지",
    "오래된 협박의 귀환",
  ],
  vandalism: [
    "놀이터 그네 파손",
    "자전거 타이어 펑크",
    "주차된 차 긁기",
    "카페 테라스 화분 깨기",
    "벽화 위의 낙서",
    "현수막 훼손",
    "도서관 책 찢기",
    "상점 유리창 금",
    "공원 동상 페인트",
    "이중 훼손",
  ],
  murder: [
    "늦은 밤 공원의 비명",
    "빵집 주방의 사고",
    "서점의 마지막 손님",
    "세탁소의 비밀",
    "옥상의 추락",
    "가라오케의 정전",
    "동네 축제의 독",
    "두 개의 알리바이",
    "오래된 우물",
    "완벽한 밀실",
  ],
};

export const CASE_NUMBERS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10] as const;

export function levelLabel(n: number): string {
  if (n === 0) return '무작위';
  if (n <= 2) return '입문';
  if (n <= 4) return '쉬움';
  if (n <= 6) return '보통';
  if (n <= 8) return '어려움';
  return n === 9 ? '매우 어려움' : '최고 난도';
}

/** 서버의 기존 난이도(1~3)로 바꾼 값. 0(무작위)은 보통. */
export function difficultyFor(n: number): 1 | 2 | 3 {
  if (n === 0) return 2;
  return n <= 4 ? 1 : n <= 7 ? 2 : 3;
}

// 서버 case_templates.json 의 levels 표와 같은 값. 숫자가 클수록 어려움.
const SUSPECTS = [4, 4, 5, 5, 5, 6, 6, 7, 7, 8];
const QUESTION_BONUS = [4, 3, 2, 1, 0, 0, -1, -2, -3, -4];

/** 사건 번호별 용의자 수(1번 4명 → 10번 8명). 0(무작위)은 서버가 고른 사건을 따릅니다. 앱 화면에는 보여 주지 않습니다. */
export function suspectsForCase(n: number): number {
  if (n <= 0) return 5;
  return SUSPECTS[Math.min(n, 10) - 1];
}

/** 사건 번호별 질문 수 가감(1번 +4 → 10번 -4). 0(무작위)은 0. */
export function questionBonusFor(n: number): number {
  if (n <= 0) return 0;
  return QUESTION_BONUS[Math.min(n, 10) - 1];
}
