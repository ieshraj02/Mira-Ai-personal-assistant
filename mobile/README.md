# MIRA for Android and iOS

The phone app talks to your own MIRA server, the same one the web app uses. Sign in with the same
account and everything syncs live: conversations, tasks, approvals, reminders and settings.

Built with Expo SDK 58 (React Native 0.88, expo-router). No paid services: reminders are local
notifications scheduled on the phone, speech-to-text goes to your server, and speech is the
phone's own text-to-speech.

## Screens

| Tab       | What it does                                                                     |
| --------- | -------------------------------------------------------------------------------- |
| Talk      | Hold the button, speak, let go. MIRA answers out loud.                          |
| Chat      | Typed conversation with streaming answers.                                       |
| Tasks     | Start a task and approve or decline steps (a badge shows how many are waiting).  |
| Reminders | Add, see and cancel reminders. They fire even when the app is closed or offline. |
| Settings  | Server and link status, assistant name, which model answers, notifications.      |

API keys, voices, voice packs, memory and connected Google or Microsoft accounts are set up in the
web app. The Settings tab has a button that opens it.

## Run it

```bash
cd mobile
npm install
npx expo start
```

Then either:

- **Expo Go** (quickest): scan the QR code. Talk, Chat, Tasks, Reminders and local notifications
  all work there.
- **Development build** (closest to the real app): `npx expo run:android` or `npx expo run:ios`
  with Android Studio or Xcode installed, or a cloud build with EAS (`npx eas build --profile
  development`; the free EAS tier is enough for personal use).

On first launch, enter your server address (for example `http://192.168.1.20:8000` on your home
network, or your HTTPS address) and sign in.

### Plain-http servers on your home network

Android blocks plain `http://` by default. `app.json` turns cleartext traffic on through
`expo-build-properties` so a LAN server works in development and builds. iOS allows LAN addresses
in development builds; for a release build, use an HTTPS address (for example through a reverse
proxy or Tailscale) rather than loosening App Transport Security.

## Checks

```bash
npm run typecheck     # tsc --noEmit
npm test              # jest (jest-expo preset)
npm run bundle-check  # expo export for Android and iOS, proves Metro can bundle everything
```

## Limits, honestly

- **No wake word on the phone.** Always-on listening drains the battery and both platforms
  restrict background microphone use. Use the Talk tab or the web/desktop wake word instead.
- **Speech-to-text needs a server provider.** The phone records audio (`.m4a`) and sends it to
  your server, which uses local faster-whisper, OpenAI or Gemini, whichever you set up.
- **Reminders** are planned up to 60 at a time (iOS keeps at most 64 pending local
  notifications). The phone re-plans whenever reminders change or it reconnects.

## What was verified

- TypeScript is clean, the unit and screen tests pass, and `expo export` bundles both Android and
  iOS.
- **Not verified:** running on a real phone or simulator. There was no device or emulator in the
  build environment, so microphone recording, notifications, the date picker and secure storage
  have only been checked against their documented APIs and in tests with mocks.
