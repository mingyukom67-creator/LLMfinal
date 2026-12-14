import { StyleSheet, View } from 'react-native';
import { Card, Checkbox } from '@/components/ui';
import { useAdminTools } from '@/state/adminTools';
import { colors, space } from '@/theme';

/** 관리자 테스트 도구 켜기/끄기 */
export function AdminToolsCard() {
  const { teleport, skipPhoto, setTeleport, setSkipPhoto } = useAdminTools();
  return (
    <Card style={{ borderColor: colors.accent }}>
      <Checkbox
        checked={teleport}
        onToggle={() => setTeleport(!teleport)}
        label="위치 이동 켜기"
        sub="지도에서 단서 장소 앞으로 바로 이동할 수 있어요(가짜 위치). 끄면 실제 GPS로 돌아가요."
      />
      <View style={styles.divider} />
      <Checkbox
        checked={skipPhoto}
        onToggle={() => setSkipPhoto(!skipPhoto)}
        label="사진 인증 생략"
        sub="현장 인증 화면에서 사진 없이 바로 단서를 열 수 있어요. 반경 50m 안이어야 하는 건 그대로예요."
      />
    </Card>
  );
}

const styles = StyleSheet.create({
  divider: { height: 1, backgroundColor: colors.border, marginVertical: space.sm },
});
