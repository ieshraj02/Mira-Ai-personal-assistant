# MIRA desktop (Tauri)

A light Windows app around your MIRA server. It shows the same web app you use in the browser
(so it's always up to date with the server) and adds:

- a tray icon: Show, Talk, Change server, Start at login, Quit
- closing the window hides it to the tray, so the wake word can keep listening
- a global hotkey, **Ctrl+Shift+Space**, that opens MIRA and starts listening
- one running copy (starting it again brings the window forward)

It uses the system WebView2 (built into Windows 10 and 11), so the installer is a few MB and it
uses far less memory than an Electron app.

Files and apps on your PC are handled by the separate [desktop agent](../agent/README.md), which
you can run alongside this app.

## Security

The remote MIRA site gets **no** access to the app's commands: only the bundled setup page in
`ui/` can call them (`src-tauri/capabilities/default.json` has no `remote` entry). The hotkey
reaches the site only as a DOM event (`mira:talk`). This was checked: a script on the remote
page calling the app was refused with "not allowed".

## Build on Windows

Prerequisites (once): [Rust](https://rustup.rs), Node.js 20+, and the "Desktop development with
C++" workload from Visual Studio Build Tools. WebView2 is already on Windows 10 and 11.

```powershell
cd desktop
npm install
npm run build        # installers in src-tauri\target\release\bundle\{nsis,msi}
npm run dev          # run without installing
```

On first start it asks for your MIRA server address (for example `https://mira.example.com`, or
`http://localhost:8000` if the server runs on the same PC). Change it later from the tray menu.
The address is stored in `%APPDATA%\app.mira.desktop\desktop.json`.

The NSIS installer installs for the current user only, so it needs no admin rights.

## What has been tested

On Linux (WebKitGTK under a virtual display): it compiles, unit tests and clippy pass, the
setup page saves the address and opens the MIRA site, sign-in works inside the window, the
hotkey reaches the site and opens Conversations, and remote calls into the app are refused.

Not yet tested: a Windows build and installer, WebView2 microphone permission, the tray menu on
Windows, start at login, and the hotkey starting voice capture (the virtual display had no
microphone).
