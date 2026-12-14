// 네이티브(iOS·안드로이드): WebView 안에서 카카오맵 JavaScript SDK 를 띄웁니다.
// Expo Go 에서도 동작합니다. 카카오 개발자 콘솔 > 플랫폼 > Web 에 http://localhost 를 등록해야 합니다.
import { useEffect, useMemo, useRef, useState } from 'react';
import { View } from 'react-native';
import { WebView, WebViewMessageEvent, WebViewProps } from 'react-native-webview';
import { MapCanvas } from '@/components/MapCanvas';
import { KAKAO_JS_KEY, KakaoMapEvent, webviewHtml } from './runtime';
import type { MapViewProps } from './types';
import type { LatLng, MapPlace } from '@/api/types';

const NO_PLACES: MapPlace[] = [];
const NO_ROUTE: LatLng[] = [];

const LOAD_TIMEOUT_MS = 8000;

// react-native-webview 14 의 클래스 타입이 React 19 타입과 맞지 않아 함수 컴포넌트 타입으로 맞춥니다.
const RNWebView = WebView as unknown as (p: WebViewProps & { ref?: React.Ref<WebView> }) => React.ReactNode;

export function KakaoMap(props: MapViewProps) {
  const { center, radiusM, places = NO_PLACES, me = null, route = NO_ROUTE, nextId = null, onPressPlace, onAddress, height } = props;
  const web = useRef<WebView>(null);
  const [status, setStatus] = useState<'loading' | 'ready' | 'failed'>(KAKAO_JS_KEY ? 'loading' : 'failed');
  const html = useMemo(() => webviewHtml(KAKAO_JS_KEY), []);
  const state = useMemo(
    () => ({ center, radiusM, places, me, route, nextId, wantAddress: !!onAddress }),
    [center, radiusM, places, me, route, nextId, onAddress],
  );

  useEffect(() => {
    if (status !== 'loading') return;
    const t = setTimeout(() => setStatus('failed'), LOAD_TIMEOUT_MS);
    return () => clearTimeout(t);
  }, [status]);

  useEffect(() => {
    if (status === 'ready') web.current?.injectJavaScript(`window.__render(${JSON.stringify(state)}); true;`);
  }, [status, state]);

  const onMessage = (e: WebViewMessageEvent) => {
    let m: KakaoMapEvent;
    try {
      m = JSON.parse(e.nativeEvent.data);
    } catch {
      return;
    }
    if (m.type === 'ready') setStatus('ready');
    else if (m.type === 'error') setStatus('failed');
    else if (m.type === 'press') {
      const p = places.find((x) => x.id === m.id);
      if (p) onPressPlace?.(p);
    } else if (m.type === 'address') onAddress?.(m.text);
  };

  if (status === 'failed') return <MapCanvas {...props} />;

  return (
    <View style={height ? { height } : { flex: 1 }}>
      <RNWebView
        ref={web}
        originWhitelist={['*']}
        source={{ html, baseUrl: 'http://localhost' }}
        onMessage={onMessage}
        javaScriptEnabled
        domStorageEnabled
        style={{ flex: 1, backgroundColor: '#141A2B' }}
        onError={() => setStatus('failed')}
        setSupportMultipleWindows={false}
      />
    </View>
  );
}
