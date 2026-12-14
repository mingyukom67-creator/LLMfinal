import type { LatLng, MapPlace } from '@/api/types';

export interface MapViewProps {
  center: LatLng;
  radiusM: number;
  places?: MapPlace[];
  me?: LatLng | null;
  route?: LatLng[];
  nextId?: string | null;
  onPressPlace?: (p: MapPlace) => void;
  /** 넘기면 지도 중심의 도로명 주소를 카카오 지오코더로 받아 알려줍니다 */
  onAddress?: (address: string) => void;
  height?: number;
  showGrid?: boolean;
}
