import { Redirect, Tabs } from 'expo-router';
import { Text } from 'react-native';
import { useSession } from '@/state/session';
import { colors } from '@/theme';

const icon = (emoji: string) =>
  function TabIcon({ focused }: { focused: boolean }) {
    return <Text style={{ fontSize: 20, opacity: focused ? 1 : 0.5 }}>{emoji}</Text>;
  };

// 화면 5~9: 하단 탭(지도·수첩·용의자·지목)
export default function TabsLayout() {
  const { gameId, newClues } = useSession();
  if (!gameId) return <Redirect href="/" />;

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.textMute,
        tabBarStyle: { backgroundColor: colors.surface, borderTopColor: colors.border, height: 64, paddingTop: 6 },
        tabBarLabelStyle: { fontSize: 11, fontWeight: '700' },
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      <Tabs.Screen name="map" options={{ title: '지도', tabBarIcon: icon('🗺️') }} />
      <Tabs.Screen
        name="notebook"
        options={{
          title: '수첩',
          tabBarIcon: icon('📒'),
          tabBarBadge: newClues > 0 ? newClues : undefined,
          tabBarBadgeStyle: { backgroundColor: colors.danger, color: '#fff', fontSize: 10 },
        }}
      />
      <Tabs.Screen name="suspects" options={{ title: '용의자', tabBarIcon: icon('🗣️') }} />
      <Tabs.Screen name="accuse" options={{ title: '지목', tabBarIcon: icon('☝️') }} />
    </Tabs>
  );
}
