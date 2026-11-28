/** First screen: which MIRA server, and your account on it. */
import { useState } from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, Text, View } from 'react-native'
import { ApiError } from '../lib/api'
import { useSession } from '../lib/session'
import { Button, C, ErrorText, Field, Muted, s } from './ui'

export function SignIn() {
  const { signIn, server } = useSession()
  const [address, setAddress] = useState(server ?? '')
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      await signIn(address, identifier.trim(), password)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Sign-in failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <KeyboardAvoidingView style={s.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={[s.content, { paddingTop: 80 }]} keyboardShouldPersistTaps="handled">
        <View
          accessibilityElementsHidden
          style={{
            width: 96,
            height: 96,
            borderRadius: 48,
            alignSelf: 'center',
            backgroundColor: C.cyan,
            borderWidth: 10,
            borderColor: C.violet,
            marginBottom: 16,
          }}
        />
        <Text style={[s.h1, { textAlign: 'center', letterSpacing: 8 }]}>MIRA</Text>
        <Muted>
          Sign in with the account you made in MIRA on the web. Your password is sent only to your
          server; the app keeps a sign-in token in the phone's secure storage.
        </Muted>
        <Field
          label="Server address"
          value={address}
          onChangeText={setAddress}
          placeholder="https://mira.example.com"
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
        />
        <Field
          label="Username or email"
          value={identifier}
          onChangeText={setIdentifier}
          autoCapitalize="none"
          autoCorrect={false}
          textContentType="username"
        />
        <Field
          label="Password"
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          textContentType="password"
          onSubmitEditing={() => void submit()}
        />
        <ErrorText>{error}</ErrorText>
        <Button
          label="Sign in"
          onPress={() => void submit()}
          busy={busy}
          disabled={!address.trim() || !identifier.trim() || !password}
        />
      </ScrollView>
    </KeyboardAvoidingView>
  )
}
