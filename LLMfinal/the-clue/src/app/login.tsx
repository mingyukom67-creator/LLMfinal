// 로그인. 지금은 관리자 계정만 들어올 수 있습니다(일반 가입은 아직 열지 않음).
import type React from 'react';
import { useRef, useState } from 'react';
import { StyleSheet, Text, TextInput, View } from 'react-native';
import { ApiError } from '@/api/types';
import { isMockApi } from '@/api/client';
import { Badge, Button, Card, ErrorText, Screen } from '@/components/ui';
import { useAuth } from '@/state/auth';
import { colors, font, radius, space } from '@/theme';

export default function LoginScreen() {
  const { login } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pwRef = useRef<React.ComponentRef<typeof TextInput>>(null);

  const ready = username.trim().length > 0 && password.length > 0;

  async function submit() {
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      // 로그인되면 레이아웃의 보호 규칙이 시작 화면으로 보냅니다.
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) setError('지금은 관리자만 이용할 수 있어요. 정식 오픈 후 다시 찾아 주세요.');
      else setError(e instanceof Error ? e.message : '로그인하지 못했어요. 다시 시도해 주세요.');
      setPassword('');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen footer={<Button label="로그인" onPress={submit} disabled={!ready} loading={busy} />}>
      <View style={styles.hero}>
        <Text style={styles.logo}>🔍</Text>
        <Text style={styles.title}>The Clue</Text>
        <Text style={styles.tagline}>AI 동네 미스터리</Text>
        <View style={{ alignItems: 'center' }}>
          <Badge label="관리자 전용 테스트 중" tone="mute" />
        </View>
      </View>

      <Card style={{ gap: space.md }}>
        <View style={{ gap: space.xs }}>
          <Text style={font.small}>아이디</Text>
          <TextInput
            value={username}
            onChangeText={setUsername}
            placeholder="관리자 아이디"
            placeholderTextColor={colors.textMute}
            style={styles.input}
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="username"
            textContentType="username"
            returnKeyType="next"
            onSubmitEditing={() => pwRef.current?.focus()}
            accessibilityLabel="아이디"
          />
        </View>
        <View style={{ gap: space.xs }}>
          <Text style={font.small}>비밀번호</Text>
          <TextInput
            ref={pwRef}
            value={password}
            onChangeText={setPassword}
            placeholder="비밀번호"
            placeholderTextColor={colors.textMute}
            style={styles.input}
            secureTextEntry
            autoCapitalize="none"
            autoComplete="current-password"
            textContentType="password"
            returnKeyType="go"
            onSubmitEditing={submit}
            accessibilityLabel="비밀번호"
          />
        </View>
        <ErrorText>{error}</ErrorText>
      </Card>

      <Text style={[font.small, styles.note]}>
        지금은 운영진 테스트 기간이라 관리자 계정으로만 들어올 수 있어요.
      </Text>
      {isMockApi ? (
        <Text style={[font.small, styles.note]}>목 데이터 모드: 개발용 관리자 계정은 .env.example 을 참고하세요.</Text>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  hero: { alignItems: 'center', gap: space.sm, paddingVertical: space.xl },
  logo: { fontSize: 56 },
  title: { ...font.title, fontSize: 34, letterSpacing: 0.5 },
  tagline: { color: colors.accent, fontWeight: '800', fontSize: 13, letterSpacing: 2, marginBottom: space.sm },
  input: {
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.bg,
    color: colors.text,
    paddingHorizontal: space.md,
    fontSize: 16,
  },
  note: { marginTop: space.md, color: colors.textMute, textAlign: 'center' },
});
