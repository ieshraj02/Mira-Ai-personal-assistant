/** Typed chat. Continues your latest conversation; "New" starts a fresh one. */

import { useEffect, useRef, useState } from 'react'
import { FlatList, KeyboardAvoidingView, Platform, Pressable, Text, TextInput, View } from 'react-native'
import { C, ErrorText, Muted, s } from '../../components/ui'
import { startTurn } from '../../lib/chat'
import { useConn, useSession } from '../../lib/session'
import type { ChatMsg } from '../../lib/types'

interface Bubble {
  id: string
  role: 'user' | 'assistant'
  text: string
  meta?: string
}

const toBubble = (m: ChatMsg): Bubble => ({
  id: m.id,
  role: m.role === 'user' ? 'user' : 'assistant',
  text: m.content,
  meta: m.role === 'assistant' && m.provider ? `${m.provider === 'anthropic' ? 'Claude' : 'Gemini'}` : undefined,
})

export default function Chat() {
  const { ep, rt } = useConn()
  const { link, settings } = useSession()
  const [items, setItems] = useState<Bubble[]>([])
  const [live, setLive] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const conversation = useRef<string | null>(null)
  const cancel = useRef<(() => void) | null>(null)
  const list = useRef<FlatList<Bubble>>(null)

  useEffect(() => {
    ep.conversations()
      .then(async (convs) => {
        if (!convs[0]) return
        conversation.current = convs[0].id
        setItems((await ep.messages(convs[0].id)).filter((m) => m.role !== 'system' && m.role !== 'tool').map(toBubble))
      })
      .catch(() => {})
  }, [ep])

  function send() {
    const t = text.trim()
    if (!t || live !== null) return
    setError(null)
    setText('')
    setItems((x) => [...x, { id: `local-${Date.now()}`, role: 'user', text: t }])
    setLive('')
    const turn = startTurn(
      rt,
      { text: t, conversationId: conversation.current },
      {
        onConversation: (id) => {
          conversation.current = id
        },
        onUpdate: (l) => setLive(l.status && !l.text ? `(${l.status})` : l.text),
        onDone: (msg) => {
          setLive(null)
          setItems((x) => [...x, toBubble(msg)])
        },
        onError: (m) => {
          setLive(null)
          setError(m)
        },
        onCancelled: () => setLive(null),
      },
    )
    if (!turn) {
      setLive(null)
      setError('Not connected to your MIRA server.')
    } else cancel.current = turn.cancel
  }

  const data: Bubble[] = live !== null ? [...items, { id: 'live', role: 'assistant', text: live || '…' }] : items

  return (
    <KeyboardAvoidingView style={s.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={90}>
      <View style={[s.row, { justifyContent: 'flex-end', paddingHorizontal: 16, paddingTop: 8 }]}>
        <Pressable
          accessibilityRole="button"
          onPress={() => {
            conversation.current = null
            setItems([])
          }}
        >
          <Text style={{ color: C.cyan }}>New chat</Text>
        </Pressable>
      </View>
      <FlatList
        ref={list}
        data={data}
        keyExtractor={(b) => b.id}
        contentContainerStyle={{ padding: 16, gap: 10 }}
        onContentSizeChange={() => list.current?.scrollToEnd({ animated: true })}
        ListEmptyComponent={<Muted>Ask {settings?.assistant_name ?? 'MIRA'} anything.</Muted>}
        renderItem={({ item }) => (
          <View
            style={{
              alignSelf: item.role === 'user' ? 'flex-end' : 'flex-start',
              maxWidth: '85%',
              backgroundColor: item.role === 'user' ? '#0e3a4a' : C.panel,
              borderColor: C.line,
              borderWidth: 1,
              borderRadius: 14,
              padding: 10,
            }}
          >
            <Text style={s.text} selectable>
              {item.text}
            </Text>
            {item.meta ? <Text style={{ color: C.mist, fontSize: 11, marginTop: 4 }}>{item.meta}</Text> : null}
          </View>
        )}
      />
      <View style={{ paddingHorizontal: 16 }}>
        <ErrorText>{error}</ErrorText>
      </View>
      <View style={[s.row, { padding: 12, borderTopWidth: 1, borderTopColor: C.line }]}>
        <TextInput
          accessibilityLabel="Message"
          style={[s.input, { flex: 1 }]}
          value={text}
          onChangeText={setText}
          placeholder={link === 'online' ? 'Message…' : 'Connecting…'}
          placeholderTextColor={C.mist}
          onSubmitEditing={send}
          returnKeyType="send"
          multiline
        />
        {live !== null ? (
          <Pressable accessibilityRole="button" accessibilityLabel="Stop" onPress={() => cancel.current?.()}>
            <Text style={{ color: C.danger, padding: 8 }}>Stop</Text>
          </Pressable>
        ) : (
          <Pressable accessibilityRole="button" accessibilityLabel="Send" onPress={send} disabled={!text.trim()}>
            <Text style={{ color: text.trim() ? C.cyan : C.mist, padding: 8, fontWeight: '600' }}>Send</Text>
          </Pressable>
        )}
      </View>
    </KeyboardAvoidingView>
  )
}
