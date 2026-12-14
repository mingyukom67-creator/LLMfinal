// 화면 6. 현장 인증
import { CameraView, useCameraPermissions } from 'expo-camera';
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Image, KeyboardAvoidingView, Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '@/api/client';
import { ApiError, MapPlace, VerifyRes } from '@/api/types';
import { Badge, Button, ErrorText } from '@/components/ui';
import { distanceM } from '@/lib/geo';
import { useAdminTools } from '@/state/adminTools';
import { useLocation } from '@/state/location';
import { useGameId, useSession } from '@/state/session';
import { colors, font, radius, space } from '@/theme';

type Phase = 'camera' | 'judging' | 'result' | 'text';

export default function VerifyScreen() {
  const { placeId } = useLocalSearchParams<{ placeId: string }>();
  const gameId = useGameId();
  const { bumpNewClues } = useSession();
  const { position } = useLocation();
  const { skipPhoto } = useAdminTools();
  const [perm, requestPerm] = useCameraPermissions();
  const cam = useRef<CameraView>(null);
  const [place, setPlace] = useState<MapPlace | null>(null);
  const [phase, setPhase] = useState<Phase>('camera');
  const [photoUri, setPhotoUri] = useState<string | null>(null);
  const [result, setResult] = useState<VerifyRes | null>(null);
  const [text, setText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [cameraReady, setCameraReady] = useState(false);

  useEffect(() => {
    if (!gameId) return;
    api.getMap(gameId).then((m) => setPlace(m.places.find((p) => p.id === placeId) ?? null), () => {});
  }, [gameId, placeId]);

  const dist = place && position ? distanceM(position, place) : null;
  const inRange = dist != null && dist <= 50;
  const name = place?.name ?? '단서 장소';

  async function submit(payload: { photo?: string; text?: string; skip_photo?: boolean }) {
    if (!position) {
      setError('현재 위치를 확인할 수 없어요');
      return;
    }
    setError(null);
    setPhase('judging');
    try {
      const r = await api.verify(gameId, { place_id: placeId, lat: position.lat, lng: position.lng, ...payload });
      if (r.result === 'fail' && payload.text != null) {
        // 글자 인증 실패는 입력 화면에 그대로 남아 다시 입력
        setError(r.hint ?? '간판 글자와 달라요');
        setPhase('text');
        return;
      }
      setResult(r);
      if (r.result === 'success') bumpNewClues();
      setPhase('result');
    } catch (e) {
      setError(e instanceof ApiError && e.status === 422 ? e.message : e instanceof Error ? e.message : '판정에 실패했어요');
      setPhase(payload.text != null ? 'text' : 'camera');
    }
  }

  async function shoot() {
    try {
      const pic = await cam.current?.takePictureAsync({ quality: 0.5, base64: true, skipProcessing: true });
      if (!pic) return;
      setPhotoUri(pic.uri);
      await submit({ photo: pic.base64 ?? pic.uri });
    } catch {
      setError('촬영에 실패했어요. 다시 시도하거나 글자로 인증해 주세요.');
    }
  }

  const canUseCamera = perm?.granted;

  return (
    <SafeAreaView style={styles.screen} edges={['top', 'bottom']}>
      <View style={styles.header}>
        <Pressable onPress={() => router.back()} hitSlop={12} accessibilityLabel="닫기">
          <Text style={styles.close}>✕</Text>
        </Pressable>
        <View style={{ flex: 1 }}>
          <Text style={font.h2} numberOfLines={1}>
            {name}
          </Text>
          <Text style={font.small}>현장 인증</Text>
        </View>
        <Badge
          tone={inRange ? 'success' : 'danger'}
          label={dist == null ? '위치 확인 중' : inRange ? `반경 50m 안 · ${Math.round(dist)}m` : `50m 밖 · ${Math.round(dist)}m`}
        />
      </View>

      {phase === 'result' && result ? (
        <ResultView result={result} name={name} photoUri={photoUri} onRetry={() => { setResult(null); setPhase('camera'); }} onText={() => setPhase('text')} />
      ) : phase === 'text' ? (
        <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={styles.textWrap}>
          <Text style={font.title}>글자로 인증</Text>
          <Text style={[font.body, { color: colors.textDim }]}>간판이나 안내판에 적힌 상호를 그대로 입력해 주세요.</Text>
          <TextInput
            value={text}
            onChangeText={setText}
            placeholder="예: 카페 모퉁이"
            placeholderTextColor={colors.textMute}
            style={styles.input}
            autoFocus
            returnKeyType="done"
            onSubmitEditing={() => text.trim() && submit({ text: text.trim() })}
          />
          <ErrorText>{error}</ErrorText>
          <Button label="인증하기" disabled={!text.trim() || !inRange} onPress={() => submit({ text: text.trim() })} />
          <Button label="다시 사진으로 인증" variant="ghost" onPress={() => { setError(null); setPhase('camera'); }} />
        </KeyboardAvoidingView>
      ) : (
        <>
          <View style={styles.cameraBox}>
            {canUseCamera ? (
              <CameraView ref={cam} style={StyleSheet.absoluteFill} facing="back" onCameraReady={() => setCameraReady(true)} />
            ) : (
              <View style={styles.noCam}>
                <Text style={{ fontSize: 40 }}>📷</Text>
                <Text style={[font.body, { textAlign: 'center' }]}>간판을 찍으려면 카메라 권한이 필요해요</Text>
                {perm?.canAskAgain !== false ? <Button label="카메라 허용" variant="secondary" onPress={requestPerm} /> : null}
              </View>
            )}
            {phase === 'judging' && photoUri ? <Image source={{ uri: photoUri }} style={StyleSheet.absoluteFill} /> : null}
            {/* 촬영 틀 */}
            <View pointerEvents="none" style={styles.frame}>
              <View style={[styles.corner, styles.tl]} />
              <View style={[styles.corner, styles.tr]} />
              <View style={[styles.corner, styles.bl]} />
              <View style={[styles.corner, styles.br]} />
            </View>
            <View pointerEvents="none" style={styles.guide}>
              <Text style={styles.guideText}>‘{name}’ 간판이 틀 안에 들어오게 찍어 주세요</Text>
              <Text style={styles.guideSub}>가게 안에 들어가지 마세요 · 사람 얼굴은 자동으로 가려져요</Text>
            </View>
            {phase === 'judging' ? (
              <View style={styles.judging}>
                <ActivityIndicator color={colors.accent} size="large" />
                <Text style={[font.body, { fontWeight: '700' }]}>간판 확인 중…</Text>
              </View>
            ) : null}
          </View>

          <View style={styles.controls}>
            <ErrorText>{error}</ErrorText>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="촬영"
              disabled={!canUseCamera || !cameraReady || !inRange || phase === 'judging'}
              onPress={shoot}
              style={({ pressed }) => [styles.shutter, (!canUseCamera || !cameraReady || !inRange) && { opacity: 0.35 }, pressed && { transform: [{ scale: 0.94 }] }]}
            >
              <View style={styles.shutterInner} />
            </Pressable>
            {!inRange && dist != null ? <Text style={font.small}>단서 장소 50m 안으로 들어가야 인증할 수 있어요</Text> : null}
            {skipPhoto ? (
              <Button label="사진 없이 인증 (관리자)" icon="⏭" variant="secondary" disabled={!inRange || phase === 'judging'} onPress={() => submit({ skip_photo: true })} />
            ) : null}
            <Button label="사진 대신 글자로 인증" variant="ghost" onPress={() => { setError(null); setPhase('text'); }} />
          </View>
        </>
      )}
    </SafeAreaView>
  );
}

function ResultView({
  result,
  name,
  photoUri,
  onRetry,
  onText,
}: {
  result: VerifyRes;
  name: string;
  photoUri: string | null;
  onRetry: () => void;
  onText: () => void;
}) {
  const ok = result.result === 'success';
  return (
    <View style={styles.resultWrap}>
      <View style={[styles.resultCard, { borderColor: ok ? colors.success : colors.danger }]}>
        <Text style={{ fontSize: 44, textAlign: 'center' }}>{ok ? '✅' : '🤔'}</Text>
        <Text style={[font.title, { textAlign: 'center' }]}>{ok ? '인증 성공!' : '간판을 찾지 못했어요'}</Text>
        <Text style={[font.small, { textAlign: 'center' }]}>
          {ok
            ? result.method === 'skip'
              ? `관리자 사진 생략으로 ‘${name}’ 인증`
              : `${result.method === 'photo' ? '사진' : '글자'}으로 ‘${name}’ 확인 · 신뢰도 ${Math.round(result.confidence * 100)}%`
            : result.hint}
        </Text>
        {photoUri && !ok ? <Image source={{ uri: photoUri }} style={styles.thumb} /> : null}
        {ok && result.clue ? (
          <View style={styles.clue}>
            <Text style={styles.clueTag}>새 단서 획득</Text>
            <Text style={styles.clueText}>{result.clue.text}</Text>
          </View>
        ) : null}
        <Text style={[font.small, { textAlign: 'center', color: colors.textMute }]}>사진은 판정 직후 삭제됐어요.</Text>
      </View>
      {ok ? (
        <>
          <Button label="수첩에서 보기" icon="📒" onPress={() => { router.back(); router.navigate('/(tabs)/notebook'); }} />
          <Button label="지도로 돌아가기" variant="secondary" onPress={() => router.back()} />
        </>
      ) : (
        <>
          <Button label="다시 찍기" icon="📸" onPress={onRetry} />
          <Button label="간판 글자로 인증" variant="secondary" onPress={onText} />
        </>
      )}
    </View>
  );
}

const C = 28;
const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  header: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.lg },
  close: { color: colors.text, fontSize: 22, width: 28 },
  cameraBox: { flex: 1, marginHorizontal: space.lg, borderRadius: radius.lg, overflow: 'hidden', backgroundColor: '#000' },
  noCam: { position: "absolute", left: 0, right: 0, top: 0, bottom: 0, alignItems: 'center', justifyContent: 'center', gap: space.md, padding: space.xl },
  frame: { position: 'absolute', left: '10%', right: '10%', top: '22%', bottom: '30%' },
  corner: { position: 'absolute', width: C, height: C, borderColor: colors.accent },
  tl: { left: 0, top: 0, borderLeftWidth: 4, borderTopWidth: 4, borderTopLeftRadius: 8 },
  tr: { right: 0, top: 0, borderRightWidth: 4, borderTopWidth: 4, borderTopRightRadius: 8 },
  bl: { left: 0, bottom: 0, borderLeftWidth: 4, borderBottomWidth: 4, borderBottomLeftRadius: 8 },
  br: { right: 0, bottom: 0, borderRightWidth: 4, borderBottomWidth: 4, borderBottomRightRadius: 8 },
  guide: { position: 'absolute', left: 0, right: 0, bottom: 18, alignItems: 'center', paddingHorizontal: space.lg, gap: 4 },
  guideText: { color: '#fff', fontWeight: '800', fontSize: 15, textAlign: 'center', textShadowColor: '#000', textShadowRadius: 4 },
  guideSub: { color: '#ddd', fontSize: 12, textAlign: 'center', textShadowColor: '#000', textShadowRadius: 4 },
  judging: { position: "absolute", left: 0, right: 0, top: 0, bottom: 0, backgroundColor: '#000a', alignItems: 'center', justifyContent: 'center', gap: space.md },
  controls: { alignItems: 'center', padding: space.lg, gap: space.sm },
  shutter: { width: 76, height: 76, borderRadius: 38, borderWidth: 4, borderColor: '#fff', alignItems: 'center', justifyContent: 'center' },
  shutterInner: { width: 60, height: 60, borderRadius: 30, backgroundColor: '#fff' },
  textWrap: { flex: 1, padding: space.lg, gap: space.md },
  input: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    color: colors.text,
    fontSize: 18,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
  },
  resultWrap: { flex: 1, padding: space.lg, gap: space.md, justifyContent: 'center' },
  resultCard: { backgroundColor: colors.surface, borderRadius: radius.lg, borderWidth: 2, padding: space.xl, gap: space.md },
  thumb: { width: '100%', height: 140, borderRadius: radius.md },
  clue: { backgroundColor: colors.paper, borderRadius: 6, padding: space.lg },
  clueTag: { color: '#8A2C2C', fontWeight: '900', fontSize: 12, marginBottom: 6 },
  clueText: { color: colors.ink, fontSize: 15, lineHeight: 23 },
});
