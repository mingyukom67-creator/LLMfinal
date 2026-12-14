// 웹: 현재 문서에 카카오맵 SDK 를 넣고 View 의 DOM 노드에 지도를 그립니다.
// 카카오 개발자 콘솔 > 플랫폼 > Web 에 개발 주소(예: http://localhost:8081)를 등록해야 합니다.
import { useEffect, useMemo, useRef, useState } from 'react';
import { View } from 'react-native';
import { MapCanvas } from '@/components/MapCanvas';
import { KAKAO_JS_KEY, KakaoMapEvent, kakaoSdkUrl, RUNTIME_JS } from './runtime';
import type { MapViewProps } from './types';
import type { LatLng, MapPlace } from '@/api/types';

const NO_PLACES: MapPlace[] = [];
const NO_ROUTE: LatLng[] = [];

type Inst = { render(s: unknown): void; relayout(): void };
type ClueWindow = Window & {
  kakao?: { maps: { load(cb: () => void): void } };
  ClueMap?: (el: HTMLElement, post: (m: KakaoMapEvent) => void) => Inst;
};

let sdkPromise: Promise<void> | null = null;
function loadSdk(): Promise<void> {
  if (sdkPromise) return sdkPromise;
  sdkPromise = new Promise<void>((resolve, reject) => {
    const w = window as ClueWindow;
    if (!w.ClueMap) {
      const rt = document.createElement('script');
      rt.text = RUNTIME_JS;
      document.head.appendChild(rt);
    }
    const s = document.createElement('script');
    s.src = kakaoSdkUrl(KAKAO_JS_KEY);
    s.onload = () => (w.kakao ? w.kakao.maps.load(() => resolve()) : reject(new Error('no kakao')));
    s.onerror = () => reject(new Error('카카오맵 SDK를 불러오지 못했어요'));
    document.head.appendChild(s);
  }).catch((e) => {
    sdkPromise = null;
    throw e;
  });
  return sdkPromise;
}

export function KakaoMap(props: MapViewProps) {
  const { center, radiusM, places = NO_PLACES, me = null, route = NO_ROUTE, nextId = null, onPressPlace, onAddress, height } = props;
  const box = useRef<React.ComponentRef<typeof View>>(null);
  const inst = useRef<Inst | null>(null);
  const handlers = useRef({ onPressPlace, onAddress, places });
  const [status, setStatus] = useState<'loading' | 'ready' | 'failed'>(KAKAO_JS_KEY ? 'loading' : 'failed');
  const state = useMemo(
    () => ({ center, radiusM, places, me, route, nextId, wantAddress: !!onAddress }),
    [center, radiusM, places, me, route, nextId, onAddress],
  );

  useEffect(() => {
    handlers.current = { onPressPlace, onAddress, places };
  }, [onPressPlace, onAddress, places]);

  useEffect(() => {
    if (!KAKAO_JS_KEY) return;
    let alive = true;
    const timer = setTimeout(() => alive && !inst.current && setStatus('failed'), 8000);
    loadSdk().then(
      () => {
        const el = box.current as unknown as HTMLElement | null;
        const w = window as ClueWindow;
        if (!alive || !el || !w.ClueMap) return;
        inst.current = w.ClueMap(el, (m) => {
          const h = handlers.current;
          if (m.type === 'press') {
            const p = h.places.find((x) => x.id === m.id);
            if (p) h.onPressPlace?.(p);
          } else if (m.type === 'address') h.onAddress?.(m.text);
        });
        setStatus('ready');
      },
      () => alive && setStatus('failed'),
    );
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    if (status === 'ready') inst.current?.render(state);
  }, [status, state]);

  if (status === 'failed') return <MapCanvas {...props} />;
  return <View ref={box} style={[{ backgroundColor: '#141A2B' }, height ? { height } : { flex: 1 }]} />;
}
