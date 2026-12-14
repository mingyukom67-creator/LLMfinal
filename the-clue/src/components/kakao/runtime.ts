// 카카오맵 JavaScript SDK 위에서 도는 지도 코드(문자열).
// 네이티브는 WebView 안에, 웹은 현재 문서에 그대로 넣어 같은 코드로 그립니다.
import type { LatLng, MapPlace } from '@/api/types';

export const KAKAO_JS_KEY = process.env.EXPO_PUBLIC_KAKAO_JS_KEY ?? '';

export const kakaoSdkUrl = (key: string) =>
  `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(key)}&autoload=false&libraries=services`;

/** 지도에 넘기는 상태. 화면 쪽 MapCanvas props 와 같습니다. */
export interface KakaoMapState {
  center: LatLng;
  radiusM: number;
  places: MapPlace[];
  me: LatLng | null;
  route: LatLng[];
  nextId: string | null;
  wantAddress: boolean;
}

/** 지도 → 앱 메시지 */
export type KakaoMapEvent =
  | { type: 'ready' }
  | { type: 'error'; message: string }
  | { type: 'press'; id: string }
  | { type: 'address'; text: string };

export const RUNTIME_JS = `
window.ClueMap = function (el, post) {
  var map = null, circle = null, routeLine = null, overlays = [], meOverlay = null, geocoder = null;
  var lastFitKey = '', lastAddrKey = '';
  function ll(p) { return new kakao.maps.LatLng(p.lat, p.lng); }
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); }
  function pin(p, isNext) {
    var locked = p.status === 'locked', done = !!p.verified;
    var bg = locked ? '#3A4160' : done ? '#5CC18B' : '#F2B544';
    var txt = locked ? '🔒' : done ? '✓' : '🔍';
    var ring = isNext ? 'box-shadow:0 0 0 8px rgba(242,181,68,.35);' : '';
    var label = (!locked && p.name) ? '<div style="margin-top:3px;padding:2px 6px;border-radius:8px;background:rgba(14,18,32,.85);color:#fff;font:700 11px sans-serif;white-space:nowrap">' + esc(p.name) + '</div>' : '';
    return '<div style="display:flex;flex-direction:column;align-items:center;cursor:pointer">' +
      '<div style="width:30px;height:30px;border-radius:15px;background:' + bg + ';border:2px solid #0E1220;display:flex;align-items:center;justify-content:center;font:900 13px sans-serif;color:#1A1405;' + ring + '">' + txt + '</div>' +
      '<div style="width:0;height:0;border-left:6px solid transparent;border-right:6px solid transparent;border-top:8px solid ' + bg + ';margin-top:-1px"></div>' + label + '</div>';
  }
  function render(s) {
    if (!map) {
      map = new kakao.maps.Map(el, { center: ll(s.center), level: 5 });
      if (kakao.maps.services) geocoder = new kakao.maps.services.Geocoder();
    }
    if (circle) circle.setMap(null);
    circle = new kakao.maps.Circle({
      center: ll(s.center), radius: s.radiusM, strokeWeight: 2, strokeColor: '#E0A12E',
      strokeOpacity: 0.9, strokeStyle: 'dash', fillColor: '#F2B544', fillOpacity: 0.08
    });
    circle.setMap(map);
    var fitKey = s.center.lat.toFixed(5) + ',' + s.center.lng.toFixed(5) + ',' + s.radiusM;
    if (fitKey !== lastFitKey) {
      lastFitKey = fitKey;
      var r = s.radiusM / 111320, rl = r / Math.cos(s.center.lat * Math.PI / 180);
      var b = new kakao.maps.LatLngBounds(
        new kakao.maps.LatLng(s.center.lat - r, s.center.lng - rl),
        new kakao.maps.LatLng(s.center.lat + r, s.center.lng + rl));
      map.setBounds(b, 12, 12, 12, 12);
    }
    if (routeLine) { routeLine.setMap(null); routeLine = null; }
    if (s.route && s.route.length > 1) {
      routeLine = new kakao.maps.Polyline({
        path: s.route.map(ll), strokeWeight: 5, strokeColor: '#2F80ED', strokeOpacity: 0.9, strokeStyle: 'shortdash'
      });
      routeLine.setMap(map);
    }
    overlays.forEach(function (o) { o.setMap(null); });
    overlays = [];
    (s.places || []).forEach(function (p) {
      var div = document.createElement('div');
      div.innerHTML = pin(p, p.id === s.nextId);
      div.onclick = function () { post({ type: 'press', id: p.id }); };
      var o = new kakao.maps.CustomOverlay({ position: ll(p), content: div, yAnchor: 1, clickable: true, zIndex: 2 });
      o.setMap(map);
      overlays.push(o);
    });
    if (meOverlay) { meOverlay.setMap(null); meOverlay = null; }
    if (s.me) {
      meOverlay = new kakao.maps.CustomOverlay({
        position: ll(s.me), zIndex: 3,
        content: '<div style="width:16px;height:16px;border-radius:8px;background:#2F80ED;border:3px solid #fff;box-shadow:0 0 0 8px rgba(47,128,237,.25)"></div>'
      });
      meOverlay.setMap(map);
    }
    if (s.wantAddress && geocoder) {
      var addrKey = s.center.lat.toFixed(4) + ',' + s.center.lng.toFixed(4);
      if (addrKey !== lastAddrKey) {
        lastAddrKey = addrKey;
        geocoder.coord2Address(s.center.lng, s.center.lat, function (res, status) {
          if (status === kakao.maps.services.Status.OK && res[0]) {
            var a = res[0].road_address ? res[0].road_address.address_name : res[0].address.address_name;
            post({ type: 'address', text: a });
          }
        });
      }
    }
  }
  return { render: render, relayout: function () { if (map) map.relayout(); } };
};
`;

/** 네이티브 WebView 에 넣는 HTML */
export function webviewHtml(key: string) {
  return `<!DOCTYPE html><html><head>
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<style>html,body,#map{margin:0;padding:0;width:100%;height:100%;background:#141A2B}</style>
</head><body><div id="map"></div>
<script>
function post(m){ window.ReactNativeWebView.postMessage(JSON.stringify(m)); }
window.onerror = function(msg){ post({type:'error', message:String(msg)}); };
${RUNTIME_JS}
var inst = null, pending = null;
window.__render = function(s){ if (inst) inst.render(s); else pending = s; };
</script>
<script src="${kakaoSdkUrl(key)}" onerror="post({type:'error',message:'카카오맵 SDK를 불러오지 못했어요'})"></script>
<script>
if (window.kakao && kakao.maps) {
  kakao.maps.load(function(){
    inst = window.ClueMap(document.getElementById('map'), post);
    post({type:'ready'});
    if (pending) inst.render(pending);
  });
}
</script>
</body></html>`;
}
