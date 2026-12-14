export const colors = {
  bg: '#0E1220',
  surface: '#171C2E',
  surfaceAlt: '#1F2640',
  border: '#2A3252',
  text: '#F2F0EA',
  textDim: '#A3A9C2',
  textMute: '#6B7294',
  accent: '#F2B544', // 탐정 수첩의 호박색
  accentDim: '#3A3020',
  danger: '#EF6461',
  dangerDim: '#3A1E24',
  success: '#5CC18B',
  successDim: '#1C3328',
  info: '#5AA9F2',
  paper: '#F5EEDC',
  ink: '#2B2620',
  map: '#141A2B',
  mapRoad: '#222A44',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };
export const radius = { sm: 8, md: 12, lg: 18, pill: 999 };

export const font = {
  title: { fontSize: 24, fontWeight: '800' as const, color: colors.text, letterSpacing: -0.5 },
  h2: { fontSize: 18, fontWeight: '700' as const, color: colors.text },
  body: { fontSize: 15, color: colors.text, lineHeight: 22 },
  small: { fontSize: 13, color: colors.textDim, lineHeight: 18 },
  caption: { fontSize: 11, color: colors.textMute, fontWeight: '600' as const, letterSpacing: 0.4 },
};

export const suspectColors: Record<string, string> = {
  s1: '#5AA9F2',
  s2: '#E58BB4',
  s3: '#8FD18B',
  s4: '#F29E5A',
  s5: '#B79BF2',
  s6: '#5AD1C9',
  s7: '#E8D35A',
};
