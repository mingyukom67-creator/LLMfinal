import * as SecureStore from 'expo-secure-store';

const KEY = 'theclue.auth.token';

/** 로그인 토큰 보관. 네이티브는 기기 보안 저장소(SecureStore)에 둡니다. */
export const tokenStore = {
  get: () => SecureStore.getItemAsync(KEY),
  set: (t: string) => SecureStore.setItemAsync(KEY, t),
  clear: () => SecureStore.deleteItemAsync(KEY),
};
