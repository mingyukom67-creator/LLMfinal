// 화면 8. 심문 채팅
import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import {
  Animated,
  FlatList,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '@/api/client';
import { ApiError, ChatMessage, Clue, PublicSuspect } from '@/api/types';
import { Avatar, Badge, Button, Loading } from '@/components/ui';
import { useGameId } from '@/state/session';
import { colors, font, radius, space, suspectColors } from '@/theme';

let tmpSeq = 0;
const nextTmpId = () => `tmp-${++tmpSeq}`;


export default function InterrogationScreen() {
  const { sid, evidence } = useLocalSearchParams<{ sid: string; evidence?: string }>();
  const gameId = useGameId();
  const [suspect, setSuspect] = useState<PublicSuspect | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [left, setLeft] = useState(15);
  const [max, setMax] = useState(15);
  const [text, setText] = useState('');
  const [clues, setClues] = useState<Clue[]>([]);
  const [attached, setAttached] = useState<Clue | null>(null);
  const [picking, setPicking] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [changedBanner, setChangedBanner] = useState(false);
  const [bannerAnim] = useState(() => new Animated.Value(0));
  const listRef = useRef<FlatList<ChatMessage>>(null);

  useEffect(() => {
    if (!gameId || !sid) return;
    api.getThread(gameId, sid).then((t) => {
      setSuspect(t.suspect);
      setMessages(t.messages);
      setLeft(t.questions_left);
      setMax(t.questions_max);
    }, (e) => setError(e.message));
    api.getNotebook(gameId).then((n) => {
      setClues(n.clues);
      if (evidence) {
        const c = n.clues.find((x) => x.id === evidence);
        if (c) {
          setAttached(c);
          setText((t) => t || '이 단서를 보세요. 어떻게 설명하실 건가요?');
        }
      }
    }, () => {});
  }, [gameId, sid, evidence]);

  useEffect(() => {
    if (!changedBanner) return;
    Animated.sequence([
      Animated.timing(bannerAnim, { toValue: 1, duration: 250, useNativeDriver: true }),
      Animated.delay(3500),
      Animated.timing(bannerAnim, { toValue: 0, duration: 250, useNativeDriver: true }),
    ]).start(() => setChangedBanner(false));
  }, [changedBanner, bannerAnim]);

  async function send(body?: string) {
    const q = (body ?? text).trim();
    if (!q || sending || left <= 0) return;
    setSending(true);
    setError(null);
    const optimistic: ChatMessage = { id: nextTmpId(), role: 'player', text: q, evidence_clue_id: attached?.id };
    setMessages((m) => [...m, optimistic]);
    setText('');
    const ev = attached?.id;
    setAttached(null);
    try {
      const r = await api.sendMessage(gameId, sid, { text: q, evidence_clue_id: ev });
      setLeft(r.questions_left);
      // 서버 기록으로 다시 맞추기(진술 변화 시스템 메시지 포함)
      const t = await api.getThread(gameId, sid);
      setMessages(t.messages);
      if (r.statement_changed) setChangedBanner(true);
    } catch (e) {
      setMessages((m) => m.filter((x) => x.id !== optimistic.id));
      setText(q);
      if (e instanceof ApiError && e.status === 429) setLeft(0);
      setError(e instanceof Error ? e.message : '답변을 받지 못했어요');
    } finally {
      setSending(false);
    }
  }

  if (!suspect) return <SafeAreaView style={styles.screen}>{error ? <Text style={styles.err}>{error}</Text> : <Loading />}</SafeAreaView>;

  const accent = suspectColors[suspect.id] ?? colors.accent;
  const out = left <= 0;

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <View style={styles.header}>
        <Pressable onPress={() => (router.canGoBack() ? router.back() : router.replace('/(tabs)/suspects'))} hitSlop={12} accessibilityLabel="뒤로">
          <Text style={styles.back}>‹</Text>
        </Pressable>
        <Avatar id={suspect.id} name={suspect.name} size={40} />
        <View style={{ flex: 1 }}>
          <Text style={font.h2}>{suspect.name}</Text>
          <Text style={font.small}>{suspect.role}</Text>
        </View>
        <View style={{ alignItems: 'flex-end', gap: 4 }}>
          <Badge label={`질문 ${left}/${max}`} tone={left <= 3 ? 'danger' : 'accent'} />
        </View>
      </View>

      {changedBanner ? (
        <Animated.View
          style={[
            styles.banner,
            { opacity: bannerAnim, transform: [{ translateY: bannerAnim.interpolate({ inputRange: [0, 1], outputRange: [-20, 0] }) }] },
          ]}
        >
          <Text style={styles.bannerText}>⚠️ {suspect.name}의 진술이 바뀌었어요! 타임라인에 기록했어요.</Text>
        </Animated.View>
      ) : null}

      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={0}>
        <FlatList
          ref={listRef}
          data={messages}
          keyExtractor={(m) => m.id}
          contentContainerStyle={styles.list}
          onContentSizeChange={() => listRef.current?.scrollToEnd({ animated: true })}
          renderItem={({ item }) => <Bubble m={item} accent={accent} clues={clues} />}
          ListFooterComponent={sending ? <Text style={[font.small, { marginLeft: space.sm }]}>{suspect.name}이(가) 생각하는 중…</Text> : undefined}
        />

        {out ? (
          <View style={styles.outBox}>
            <Text style={[font.body, { textAlign: 'center' }]}>질문 {max}회를 모두 썼어요. 이제 범인을 지목할 차례예요.</Text>
            <Button label="범인 지목하러 가기" onPress={() => router.navigate('/(tabs)/accuse')} />
          </View>
        ) : (
          <View style={styles.composer}>
            {attached ? (
              <View style={styles.attached}>
                <Text style={styles.attachedText} numberOfLines={1}>
                  📎 증거 {attached.id.replace('c', '#')} · {attached.text}
                </Text>
                <Pressable onPress={() => setAttached(null)} hitSlop={10}>
                  <Text style={{ color: colors.ink, fontWeight: '900' }}>✕</Text>
                </Pressable>
              </View>
            ) : null}
            {error ? <Text style={styles.err}>{error}</Text> : null}
            <View style={styles.inputRow}>
              <Pressable onPress={() => setPicking(true)} style={styles.evBtn} accessibilityLabel="증거 제시">
                <Text style={{ fontSize: 18 }}>📎</Text>
                <Text style={styles.evLabel}>증거</Text>
              </Pressable>
              <TextInput
                value={text}
                onChangeText={setText}
                placeholder="질문을 입력하세요"
                placeholderTextColor={colors.textMute}
                style={styles.input}
                multiline
                maxLength={200}
                onSubmitEditing={() => send()}
                blurOnSubmit
              />
              <Pressable onPress={() => send()} disabled={!text.trim() || sending} style={[styles.sendBtn, (!text.trim() || sending) && { opacity: 0.4 }]}>
                <Text style={{ color: '#1A1405', fontWeight: '900' }}>↑</Text>
              </Pressable>
            </View>
          </View>
        )}
      </KeyboardAvoidingView>

      <Modal visible={picking} transparent animationType="slide" onRequestClose={() => setPicking(false)}>
        <Pressable style={{ flex: 1, backgroundColor: '#0008' }} onPress={() => setPicking(false)} />
        <View style={styles.sheet}>
          <Text style={font.h2}>제시할 증거 고르기</Text>
          {clues.length === 0 ? <Text style={font.small}>아직 찾은 단서가 없어요.</Text> : null}
          <ScrollView style={{ maxHeight: 380 }} contentContainerStyle={{ gap: space.sm }}>
            {clues.map((c) => (
              <Pressable
                key={c.id}
                style={styles.pickClue}
                onPress={() => {
                  setAttached(c);
                  setPicking(false);
                  if (!text.trim()) setText('이 단서를 보세요. 어떻게 설명하실 건가요?');
                }}
              >
                <Text style={styles.clueId}>단서 {c.id.replace('c', '#')} · {c.place_name}</Text>
                <Text style={{ color: colors.ink, lineHeight: 21 }}>{c.text}</Text>
              </Pressable>
            ))}
          </ScrollView>
          <Button label="닫기" variant="ghost" onPress={() => setPicking(false)} />
        </View>
      </Modal>
    </SafeAreaView>
  );
}

function Bubble({ m, accent, clues }: { m: ChatMessage; accent: string; clues: Clue[] }) {
  if (m.role === 'system') {
    return (
      <View style={styles.sysWrap}>
        <Text style={styles.sysText}>⚠️ {m.text}</Text>
      </View>
    );
  }
  const mine = m.role === 'player';
  const ev = m.evidence_clue_id ? clues.find((c) => c.id === m.evidence_clue_id) : null;
  return (
    <View style={[styles.bubbleRow, mine && { justifyContent: 'flex-end' }]}>
      <View style={[styles.bubble, mine ? styles.mine : [styles.theirs, { borderLeftColor: accent }]]}>
        {m.evidence_clue_id ? (
          <View style={styles.evTag}>
            <Text style={styles.evTagText} numberOfLines={2}>
              📎 증거 {m.evidence_clue_id.replace('c', '#')}
              {ev ? ` · ${ev.text}` : ''}
            </Text>
          </View>
        ) : null}
        <Text style={[styles.bubbleText, mine && { color: '#1A1405' }]}>{m.text}</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  back: { color: colors.text, fontSize: 32, lineHeight: 34, width: 20 },
  banner: {
    position: 'absolute',
    top: 80,
    left: space.lg,
    right: space.lg,
    zIndex: 10,
    backgroundColor: colors.danger,
    borderRadius: radius.md,
    padding: space.md,
  },
  bannerText: { color: '#fff', fontWeight: '800', textAlign: 'center' },
  list: { padding: space.lg, gap: space.md },
  bubbleRow: { flexDirection: 'row' },
  bubble: { maxWidth: '82%', borderRadius: radius.lg, paddingHorizontal: space.lg, paddingVertical: space.md },
  mine: { backgroundColor: colors.accent, borderBottomRightRadius: 4 },
  theirs: { backgroundColor: colors.surfaceAlt, borderBottomLeftRadius: 4, borderLeftWidth: 3 },
  bubbleText: { color: colors.text, fontSize: 15, lineHeight: 22 },
  evTag: { backgroundColor: '#0002', borderRadius: 6, padding: 6, marginBottom: 6 },
  evTagText: { color: '#3A2A00', fontSize: 12, fontWeight: '700' },
  sysWrap: { alignItems: 'center' },
  sysText: { color: colors.danger, backgroundColor: colors.dangerDim, fontSize: 12, fontWeight: '700', paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999, overflow: 'hidden' },
  turn: { flexDirection: 'row', alignItems: 'baseline', gap: space.sm },
  turnText: { color: colors.accent, fontWeight: '900', fontSize: 14 },
  turnSub: { color: colors.textMute, fontSize: 11 },
  composer: { borderTopWidth: 1, borderTopColor: colors.border, padding: space.md, gap: space.sm },
  attached: { flexDirection: 'row', alignItems: 'center', gap: space.sm, backgroundColor: colors.paper, borderRadius: radius.sm, padding: space.sm },
  attachedText: { flex: 1, color: colors.ink, fontSize: 13, fontWeight: '600' },
  inputRow: { flexDirection: 'row', alignItems: 'flex-end', gap: space.sm },
  evBtn: { alignItems: 'center', justifyContent: 'center', width: 48, height: 46, borderRadius: radius.md, backgroundColor: colors.surfaceAlt },
  evLabel: { color: colors.textDim, fontSize: 10, fontWeight: '700' },
  input: {
    flex: 1,
    minHeight: 46,
    maxHeight: 110,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    color: colors.text,
    fontSize: 15,
    paddingHorizontal: space.md,
    paddingTop: 12,
    paddingBottom: 12,
  },
  sendBtn: { width: 46, height: 46, borderRadius: 23, backgroundColor: colors.accent, alignItems: 'center', justifyContent: 'center' },
  outBox: { padding: space.lg, gap: space.md, borderTopWidth: 1, borderTopColor: colors.border },
  sheet: { backgroundColor: colors.surface, padding: space.lg, gap: space.md, borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg, paddingBottom: space.xxl },
  pickClue: { backgroundColor: colors.paper, borderRadius: 6, padding: space.md, gap: 4 },
  clueId: { color: '#8A2C2C', fontWeight: '900', fontSize: 12 },
  err: { color: colors.danger, fontSize: 13, padding: space.sm },
});
