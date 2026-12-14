import { DarkTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { Platform, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { MovementLock } from '@/components/MovementLock';
import { Loading } from '@/components/ui';
import { AdminToolsProvider } from '@/state/adminTools';
import { AuthProvider, useAuth } from '@/state/auth';
import { LocationProvider } from '@/state/location';
import { SessionProvider } from '@/state/session';
import { colors } from '@/theme';

/** 웹에서는 데스크톱 화면에서도 휴대폰 크기(최대 430px)로 가운데에 보여 줍니다. */
const PHONE_MAX_WIDTH = 430;
const isWeb = Platform.OS === 'web';

const theme = {
  ...DarkTheme,
  colors: { ...DarkTheme.colors, background: colors.bg, card: colors.surface, primary: colors.accent, text: colors.text, border: colors.border },
};

/** 로그인한 관리자만 게임 화면에 들어갈 수 있고, 그 외에는 로그인 화면만 열립니다. */
function AppStack() {
  const { loading, isAdmin } = useAuth();
  if (loading) return <Loading label="로그인 정보를 확인하는 중" />;
  return (
    <>
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg } }}>
        <Stack.Protected guard={!isAdmin}>
          <Stack.Screen name="login" />
        </Stack.Protected>
        <Stack.Protected guard={isAdmin}>
          <Stack.Screen name="index" />
          <Stack.Screen name="new" />
          <Stack.Screen name="generating" options={{ gestureEnabled: false }} />
          <Stack.Screen name="briefing" options={{ gestureEnabled: false }} />
          <Stack.Screen name="(tabs)" options={{ gestureEnabled: false }} />
          <Stack.Screen name="verify/[placeId]" options={{ presentation: 'fullScreenModal' }} />
          <Stack.Screen name="result" options={{ gestureEnabled: false }} />
        </Stack.Protected>
      </Stack>
      {/* 모든 화면 위에 덮이는 이동 감지 잠금(로그인 후에만) */}
      {isAdmin ? <MovementLock /> : null}
    </>
  );
}

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <AuthProvider>
        <SessionProvider>
          <LocationProvider>
            <AdminToolsProvider>
            <ThemeProvider value={theme}>
              <View style={isWeb ? { flex: 1, backgroundColor: '#05070c', alignItems: 'center' } : { flex: 1 }}>
                <View
                  style={[
                    { flex: 1, width: '100%', backgroundColor: colors.bg },
                    isWeb && { maxWidth: PHONE_MAX_WIDTH, borderLeftWidth: 1, borderRightWidth: 1, borderColor: colors.border, overflow: 'hidden' },
                  ]}
                >
                  <StatusBar style="light" />
                  <AppStack />
                </View>
              </View>
            </ThemeProvider>
            </AdminToolsProvider>
          </LocationProvider>
        </SessionProvider>
      </AuthProvider>
    </SafeAreaProvider>
  );
}
