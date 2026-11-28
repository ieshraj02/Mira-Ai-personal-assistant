/**
 * Talk: hold the orb, speak, let go. The recording goes to your MIRA server for speech
 * recognition (free local Whisper or a cloud engine you have a key for), the answer streams
 * back over the realtime link, and the phone reads it aloud with its own voice.
 */
import {
  AudioModule,
  RecordingPresets,
  setAudioModeAsync,
  useAudioRecorder,
} from 'expo-audio'
import * as Speech from 'expo-speech'
import { useEffect, useRef, useState } from 'react'
import { Animated, Pressable, ScrollView, Text, View } from 'react-native'
import { C, ErrorText, Muted, s } from '../../components/ui'
import { ApiError } from '../../lib/api'
import { startTurn } from '../../lib/chat'
import { chooseStt, speechRate } from '../../lib/plan'
import { useConn, useSession } from '../../lib/session'

type State = 'idle' | 'listening' | 'thinking' | 'speaking'

const LABEL: Record<State, string> = {
  idle: 'Hold to talk',
  listening: 'Listening… let go when you’re done',
  thinking: 'Thinking…',
  speaking: 'Speaking… tap to stop',
}

export default function Talk() {
  const { ep, rt } = useConn()
  const { settings, capabilities, link, can } = useSession()
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY)
  const [state, setState] = useState<State>('idle')
  const [heard, setHeard] = useState('')
  const [reply, setReply] = useState('')
  const [error, setError] = useState<string | null>(null)
  const conversation = useRef<string | null>(null)
  const pulse = useRef(new Animated.Value(1)).current
  const name = settings?.assistant_name ?? 'MIRA'

  useEffect(() => {
    if (state === 'idle') {
      pulse.setValue(1)
      return
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 1.08, duration: 600, useNativeDriver: true }),
        Animated.timing(pulse, { toValue: 1, duration: 600, useNativeDriver: true }),
      ]),
    )
    loop.start()
    return () => loop.stop()
  }, [state, pulse])

  async function begin() {
    if (state === 'speaking') {
      Speech.stop()
      setState('idle')
      return
    }
    if (state !== 'idle') return
    setError(null)
    const perm = await AudioModule.requestRecordingPermissionsAsync()
    if (!perm.granted) {
      setError('MIRA needs the microphone to hear you. Allow it in your phone settings.')
      return
    }
    await setAudioModeAsync({ playsInSilentMode: true, allowsRecording: true })
    await recorder.prepareToRecordAsync()
    recorder.record()
    setState('listening')
  }

  async function finish() {
    if (state !== 'listening') return
    setState('thinking')
    try {
      await recorder.stop()
      await setAudioModeAsync({ playsInSilentMode: true, allowsRecording: false })
      const uri = recorder.uri
      const engine = chooseStt(settings, capabilities)
      if (!uri) throw new Error('Nothing was recorded.')
      if (!engine)
        throw new Error(
          'No speech recognition is set up on your server. Ask the admin to enable the free local one, or add a Gemini or OpenAI key.',
        )
      const { text } = await ep.transcribe(uri, engine)
      if (!text.trim()) {
        setState('idle')
        setError('I didn’t catch that. Try again a little closer to the phone.')
        return
      }
      setHeard(text)
      setReply('')
      const turn = startTurn(
        rt,
        { text, conversationId: conversation.current, voice: true },
        {
          onConversation: (id) => {
            conversation.current = id
          },
          onUpdate: (live) => setReply(live.text),
          onDone: (msg) => {
            setReply(msg.content)
            setState('speaking')
            Speech.speak(msg.content, {
              rate: speechRate(settings),
              onDone: () => setState('idle'),
              onStopped: () => setState('idle'),
              onError: () => setState('idle'),
            })
          },
          onError: (m) => {
            setError(m)
            setState('idle')
          },
          onCancelled: () => setState('idle'),
        },
      )
      if (!turn) throw new Error('Not connected to your MIRA server yet.')
    } catch (e) {
      setError(e instanceof ApiError || e instanceof Error ? e.message : 'Something went wrong.')
      setState('idle')
    }
  }

  return (
    <ScrollView style={s.screen} contentContainerStyle={[s.content, { alignItems: 'center', paddingTop: 32 }]}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={state === 'speaking' ? 'Stop speaking' : `Hold to talk to ${name}`}
        accessibilityHint="Press and hold while you speak, then let go"
        disabled={!can('chat') || link !== 'online'}
        onPressIn={() => void begin().catch((e) => setError(String(e)))}
        onPressOut={() => void finish()}
      >
        <Animated.View
          style={{
            width: 200,
            height: 200,
            borderRadius: 100,
            backgroundColor: state === 'listening' ? C.cyan : '#0e7490',
            borderWidth: 16,
            borderColor: state === 'thinking' ? C.amber : C.violet,
            transform: [{ scale: pulse }],
            opacity: !can('chat') || link !== 'online' ? 0.4 : 1,
          }}
        />
      </Pressable>
      <Text style={[s.text, { marginTop: 16 }]}>
        {link !== 'online' ? 'Connecting to your server…' : !can('chat') ? 'Add a Gemini or Claude key on the web first.' : LABEL[state]}
      </Text>
      <ErrorText>{error}</ErrorText>
      {heard ? (
        <View style={[s.card, { alignSelf: 'stretch' }]}>
          <Muted>You said</Muted>
          <Text style={s.text}>{heard}</Text>
        </View>
      ) : null}
      {reply ? (
        <View style={[s.card, { alignSelf: 'stretch' }]}>
          <Muted>{name}</Muted>
          <Text style={s.text}>{reply}</Text>
        </View>
      ) : null}
    </ScrollView>
  )
}
