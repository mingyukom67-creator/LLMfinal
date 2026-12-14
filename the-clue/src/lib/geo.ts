import type { LatLng } from '@/api/types';

const R = 6371000;
const toRad = (d: number) => (d * Math.PI) / 180;

/** 두 좌표 사이 거리(m) */
export function distanceM(a: LatLng, b: LatLng): number {
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

/** 기준점에서 동쪽 dx m, 북쪽 dy m 떨어진 좌표 */
export function offsetM(origin: LatLng, dx: number, dy: number): LatLng {
  return {
    lat: origin.lat + (dy / R) * (180 / Math.PI),
    lng: origin.lng + (dx / (R * Math.cos(toRad(origin.lat)))) * (180 / Math.PI),
  };
}

/** 기준점 대비 (동쪽 m, 북쪽 m) */
export function toLocalM(origin: LatLng, p: LatLng): { x: number; y: number } {
  return {
    x: toRad(p.lng - origin.lng) * R * Math.cos(toRad(origin.lat)),
    y: toRad(p.lat - origin.lat) * R,
  };
}

export function formatDistance(m: number): string {
  return m >= 1000 ? `${(m / 1000).toFixed(1)}km` : `${Math.round(m)}m`;
}

export function formatClock(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const mm = Math.floor(s / 60);
  const ss = s % 60;
  return `${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`;
}

/** 서울시청. 위치 권한이 없을 때의 기본 위치 */
export const DEFAULT_LOCATION: LatLng = { lat: 37.5663, lng: 126.9779 };
