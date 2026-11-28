/** Shared look for the phone app, matching the web app's dark glass style. */
import type { ReactNode } from 'react'
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
  type StyleProp,
  type ViewStyle,
} from 'react-native'

export const C = {
  void: '#05070f',
  panel: '#0b1120',
  line: '#23304a',
  frost: '#e6f1ff',
  mist: '#8ea3bf',
  cyan: '#22d3ee',
  violet: '#8b5cf6',
  ok: '#34d399',
  amber: '#fcd34d',
  danger: '#fb7185',
}

export function Card({ title, children, style }: { title?: string; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return (
    <View style={[s.card, style]}>
      {title ? <Text style={s.cardTitle}>{title}</Text> : null}
      {children}
    </View>
  )
}

export function Button({
  label,
  onPress,
  kind = 'primary',
  disabled,
  busy,
}: {
  label: string
  onPress: () => void
  kind?: 'primary' | 'ghost' | 'danger'
  disabled?: boolean
  busy?: boolean
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled || !!busy }}
      disabled={disabled || busy}
      onPress={onPress}
      style={({ pressed }) => [
        s.btn,
        kind === 'primary' && s.btnPrimary,
        kind === 'ghost' && s.btnGhost,
        kind === 'danger' && s.btnDanger,
        (disabled || busy) && { opacity: 0.5 },
        pressed && { opacity: 0.8 },
      ]}
    >
      {busy ? (
        <ActivityIndicator color={kind === 'primary' ? C.void : C.frost} />
      ) : (
        <Text style={[s.btnText, kind === 'primary' && { color: C.void }, kind === 'danger' && { color: C.danger }]}>
          {label}
        </Text>
      )}
    </Pressable>
  )
}

export function Field(props: TextInputProps & { label: string }) {
  const { label, style, ...rest } = props
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={s.label}>{label}</Text>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={C.mist}
        style={[s.input, style]}
        {...rest}
      />
    </View>
  )
}

export function Pill({ text, color = C.mist }: { text: string; color?: string }) {
  return (
    <View style={[s.pill, { borderColor: color }]}>
      <Text style={[s.pillText, { color }]}>{text.toUpperCase()}</Text>
    </View>
  )
}

export function Muted({ children }: { children: ReactNode }) {
  return <Text style={s.muted}>{children}</Text>
}

export function ErrorText({ children }: { children: ReactNode }) {
  return children ? (
    <Text accessibilityRole="alert" style={s.error}>
      {children}
    </Text>
  ) : null
}

export const s = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.void },
  content: { padding: 16, gap: 12 },
  h1: { color: C.frost, fontSize: 24, fontWeight: '300' },
  text: { color: C.frost, fontSize: 15 },
  card: {
    backgroundColor: C.panel,
    borderColor: C.line,
    borderWidth: 1,
    borderRadius: 16,
    padding: 14,
  },
  cardTitle: { color: C.frost, fontSize: 17, fontWeight: '300', marginBottom: 10 },
  btn: {
    minHeight: 44,
    paddingHorizontal: 16,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
  },
  btnPrimary: { backgroundColor: C.cyan },
  btnGhost: { borderWidth: 1, borderColor: C.line },
  btnDanger: { borderWidth: 1, borderColor: C.danger },
  btnText: { color: C.frost, fontSize: 15, fontWeight: '600' },
  label: { color: C.mist, fontSize: 12, marginBottom: 6, textTransform: 'uppercase', letterSpacing: 1 },
  input: {
    minHeight: 44,
    borderWidth: 1,
    borderColor: C.line,
    borderRadius: 10,
    paddingHorizontal: 12,
    color: C.frost,
    backgroundColor: '#070b16',
    fontSize: 15,
  },
  pill: { borderWidth: 1, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2, alignSelf: 'flex-start' },
  pillText: { fontSize: 10, letterSpacing: 1 },
  muted: { color: C.mist, fontSize: 13, lineHeight: 19 },
  error: { color: C.danger, fontSize: 14 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
})
