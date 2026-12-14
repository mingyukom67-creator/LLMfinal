import { createMockApi } from './mock';
import {
  AccusationReq,
  AccusationRes,
  ApiError,
  ConsentReq,
  CreateGameReq,
  CreateGameRes,
  CreateUserReq,
  CreateUserRes,
  GameBriefingRes,
  GameStatusRes,
  LoginReq,
  LoginRes,
  MapRes,
  MeRes,
  NotebookRes,
  ResultRes,
  SendMessageReq,
  SendMessageRes,
  SuspectThreadRes,
  TestCasesRes,
  VerifyReq,
  VerifyRes,
} from './types';

/** 화면이 쓰는 API 전체. 목(mock)과 실제 HTTP 구현이 같은 모양을 따릅니다. */
export interface Api {
  setToken(token: string | null): void;
  login(body: LoginReq): Promise<LoginRes>;
  me(): Promise<MeRes>;
  createUser(body: CreateUserReq): Promise<CreateUserRes>;
  createConsent(body: ConsentReq): Promise<void>;
  createGame(body: CreateGameReq): Promise<CreateGameRes>;
  listTestCases(): Promise<TestCasesRes>;
  getStatus(gameId: string): Promise<GameStatusRes>;
  cancelGame(gameId: string): Promise<void>;
  getGame(gameId: string): Promise<GameBriefingRes>;
  getMap(gameId: string, here?: { lat: number; lng: number }, target?: string): Promise<MapRes>;
  verify(gameId: string, body: VerifyReq): Promise<VerifyRes>;
  getNotebook(gameId: string): Promise<NotebookRes>;
  putMemo(gameId: string, text: string): Promise<void>;
  /** 명세에 없는 보조 API(대화 기록 조회). 서버에 GET /games/{id}/suspects/{sid}/messages 추가 제안 */
  getThread(gameId: string, suspectId: string): Promise<SuspectThreadRes>;
  sendMessage(gameId: string, suspectId: string, body: SendMessageReq): Promise<SendMessageRes>;
  accuse(gameId: string, body: AccusationReq): Promise<AccusationRes>;
  getResult(gameId: string): Promise<ResultRes>;
}

function createHttpApi(baseUrl: string): Api {
  let token: string | null = null;

  async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
    const res = await fetch(`${baseUrl}${path}`, {
      method,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) {
      let message = `요청이 실패했어요 (${res.status})`;
      try {
        const data = await res.json();
        if (typeof data?.detail === 'string') message = data.detail;
      } catch {
        // 본문이 JSON이 아니면 기본 문구 사용
      }
      throw new ApiError(res.status, message);
    }
    if (res.status === 201 || res.status === 204) {
      const text = await res.text();
      return (text ? JSON.parse(text) : undefined) as T;
    }
    return (await res.json()) as T;
  }

  return {
    setToken: (t) => {
      token = t;
    },
    login: (b) => req('POST', '/auth/login', b),
    me: () => req('GET', '/auth/me'),
    createUser: (b) => req('POST', '/users', b),
    createConsent: (b) => req('POST', '/consents', b),
    createGame: (b) => req('POST', '/games', b),
    listTestCases: () => req('GET', '/test-cases'),
    getStatus: (id) => req('GET', `/games/${id}/status`),
    cancelGame: (id) => req('POST', `/games/${id}/cancel`),
    getGame: (id) => req('GET', `/games/${id}`),
    getMap: (id, here, target) => {
      const q = [here ? `lat=${here.lat}&lng=${here.lng}` : '', target ? `target=${encodeURIComponent(target)}` : ''].filter(Boolean).join('&');
      return req('GET', `/games/${id}/map${q ? `?${q}` : ''}`);
    },
    verify: (id, b) => req('POST', `/games/${id}/verify`, b),
    getNotebook: (id) => req('GET', `/games/${id}/notebook`),
    putMemo: (id, text) => req('PUT', `/games/${id}/memo`, { text }),
    getThread: (id, sid) => req('GET', `/games/${id}/suspects/${sid}/messages`),
    sendMessage: (id, sid, b) => req('POST', `/games/${id}/suspects/${sid}/messages`, b),
    accuse: (id, b) => req('POST', `/games/${id}/accusation`, b),
    getResult: (id) => req('GET', `/games/${id}/result`),
  };
}

const baseUrl = process.env.EXPO_PUBLIC_API_URL;

/** EXPO_PUBLIC_API_URL 이 있으면 실제 서버, 없으면 목 API 를 씁니다. */
export const api: Api = baseUrl ? createHttpApi(baseUrl.replace(/\/$/, '')) : createMockApi();
export const isMockApi = !baseUrl;
