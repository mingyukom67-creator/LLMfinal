const KEY = 'theclue.auth.token';

/** 웹은 SecureStore 가 없어 sessionStorage 에 둡니다(탭을 닫으면 로그아웃). */
export const tokenStore = {
  get: async () => (typeof sessionStorage === 'undefined' ? null : sessionStorage.getItem(KEY)),
  set: async (t: string) => sessionStorage.setItem(KEY, t),
  clear: async () => sessionStorage.removeItem(KEY),
};
