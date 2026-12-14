// 화면 1. 시작·권한
import { useCameraPermissions } from 'expo-camera';
import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { api, isMockApi } from '@/api/client';
import { AdminToolsCard } from '@/components/AdminToolsCard';
import { Badge, Button, Card, Checkbox, ErrorText, Screen, SectionLabel } from '@/components/ui';
import { useAuth } from '@/state/auth';
import { useLocation } from '@/state/location';
import { useSession } from '@/state/session';
import { colors, font, space } from '@/theme';

const CONSENT_VERSION = '2026-11-v1';

const SAFETY = [
  { icon: '🚶', text: '걷는 중에는 화면이 잠깁니다. 멈춰서 확인하세요.' },
  { icon: '🏪', text: '가게 안에 들어갈 필요가 없어요. 외부 간판만 찍으면 됩니다.' },
  { icon: '🌙', text: '밤에는 대로변·영업 중인 장소만 단서로 나와요.' },
  { icon: '📷', text: '사진은 판정 직후 삭제되고, 얼굴은 자동으로 가려집니다.' },
];

export default function StartScreen() {
  const { setConsented } = useSession();
  const { user, logout, isAdmin } = useAuth();
  const { requestPermission } = useLocation();
  const [, requestCamera] = useCameraPermissions();
  const [agreeLocationInfo, setAgreeLocationInfo] = useState(false);
  const [agreeTerms, setAgreeTerms] = useState(false);
  const [agreeCamera, setAgreeCamera] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const allRequired = agreeLocationInfo && agreeTerms;

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const locOk = await requestPermission();
      if (!locOk) {
        setError('위치 권한이 없으면 동네 사건을 만들 수 없어요. 설정에서 위치 권한을 허용해 주세요.');
        return;
      }
      if (agreeCamera) await requestCamera().catch(() => null);
      // 로그인한 계정의 토큰으로 동의 이력을 남깁니다(익명 사용자 생성은 로그인으로 대체).
      await api.createConsent({ type: 'location', version: CONSENT_VERSION });
      if (agreeCamera) await api.createConsent({ type: 'camera', version: CONSENT_VERSION });
      setConsented(true);
      router.replace('/new');
    } catch (e) {
      setError(e instanceof Error ? e.message : '문제가 생겼어요. 다시 시도해 주세요.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen
      footer={
        <>
          <Button label="동의하고 시작하기" onPress={start} disabled={!allRequired} loading={busy} />
          <ErrorText>{error}</ErrorText>
        </>
      }
    >
      <View style={styles.hero}>
        <Text style={styles.logo}>🔍</Text>
        <Text style={styles.title}>The Clue</Text>
        <Text style={styles.tagline}>AI 동네 미스터리</Text>
        <Text style={[font.body, { color: colors.textDim, textAlign: 'center' }]}>
          우리 동네 1km가 사건 현장이 됩니다.{'\n'}걸으며 단서를 모으고 범인을 지목하세요.
        </Text>
        <View style={styles.badges}>
          <Badge label={`${user?.name ?? '관리자'} 로그인됨`} tone="success" />
          {isMockApi ? <Badge label="목 데이터로 실행 중" tone="mute" /> : null}
        </View>
        <Button label="로그아웃" variant="ghost" onPress={logout} style={{ alignSelf: 'center', minHeight: 40 }} />
      </View>

      {isAdmin ? (
        <>
          <SectionLabel>관리자 테스트 도구</SectionLabel>
          <AdminToolsCard />
        </>
      ) : null}

      <SectionLabel>안전하게 플레이하기</SectionLabel>
      <Card style={{ gap: space.md }}>
        {SAFETY.map((s) => (
          <View key={s.text} style={styles.safetyRow}>
            <Text style={styles.safetyIcon}>{s.icon}</Text>
            <Text style={[font.body, { flex: 1 }]}>{s.text}</Text>
          </View>
        ))}
      </Card>

      <SectionLabel>권한과 동의</SectionLabel>
      <Card>
        <Checkbox
          required
          checked={agreeLocationInfo}
          onToggle={() => setAgreeLocationInfo((v) => !v)}
          label="개인위치정보 수집·이용 동의"
          sub="단서 장소 도착 확인과 보행 안전을 위해 게임 중에만 위치를 쓰고, 게임이 끝나면 위치 이력을 파기합니다."
        />
        <View style={styles.divider} />
        <Checkbox
          required
          checked={agreeTerms}
          onToggle={() => setAgreeTerms((v) => !v)}
          label="위치기반서비스 이용약관 동의"
        />
        <View style={styles.divider} />
        <Checkbox
          checked={agreeCamera}
          onToggle={() => setAgreeCamera((v) => !v)}
          label="카메라 사용"
          sub="현장 간판 촬영으로 인증해요. 거부하면 간판 글자 입력으로 인증합니다."
        />
      </Card>
      <Text style={[font.small, { marginTop: space.md, color: colors.textMute }]}>
        동의 이력(항목·버전·시각)은 법령에 따라 보관됩니다. 동의 버전 {CONSENT_VERSION}
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { alignItems: 'center', gap: space.sm, paddingVertical: space.xl },
  badges: { flexDirection: 'row', gap: space.sm, flexWrap: 'wrap', justifyContent: 'center' },
  logo: { fontSize: 56 },
  title: { ...font.title, fontSize: 34, letterSpacing: 0.5 },
  tagline: { color: colors.accent, fontWeight: '800', fontSize: 13, letterSpacing: 2, marginBottom: space.sm },
  safetyRow: { flexDirection: 'row', gap: space.md, alignItems: 'flex-start' },
  safetyIcon: { fontSize: 20, width: 28, textAlign: 'center' },
  divider: { height: 1, backgroundColor: colors.border, marginVertical: space.sm },
});
