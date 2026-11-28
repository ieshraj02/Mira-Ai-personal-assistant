# MIRA desktop agent

A small background program that lets MIRA's task engine work with files and apps on your PC.
It only does what a task asks, only inside the folders and apps you list, and the MIRA server
asks you first before anything that creates, moves or deletes a file.

| What | How it's limited |
| --- | --- |
| Read and list files | Only inside `allowed_folders`. Links that point outside are refused. |
| Create, move, delete files | Same folders, and you approve each one in MIRA first. Deletes go to the Recycle Bin. Each change is checked afterwards (the file is read back). |
| Open apps | Only apps listed under `[apps]`. |
| Read web pages | Off unless `browser = true` (headless Chromium, needs the `browser` extra). |

Your sign-in is kept in Windows Credential Manager (via `keyring`), never in a plain file.

## Install (Windows)

You need Python 3.11 or newer from python.org.

```powershell
cd agent
py -m venv .venv
.venv\Scripts\pip install .            # or: pip install ".[browser]" then: playwright install chromium
.venv\Scripts\mira-agent config        # creates %APPDATA%\MIRA\agent.toml and prints its path
notepad %APPDATA%\MIRA\agent.toml      # set server, device_name, allowed_folders, apps
.venv\Scripts\mira-agent login         # once; asks for your MIRA username and password
.venv\Scripts\mira-agent run
```

Example `agent.toml`:

```toml
server = "https://mira.example.com"
device_name = "Desk PC"
allowed_folders = ["~/Documents/MIRA", "~/Downloads"]
browser = false

[apps]
Notepad = 'C:\Windows\System32\notepad.exe'
Calculator = 'C:\Windows\System32\calc.exe'
```

Restart the agent after editing the file. The Tasks page in MIRA shows "Desk PC connected" while it runs.

## Start it at login

Pick one:

- Task Scheduler (runs hidden):
  ```powershell
  schtasks /Create /SC ONLOGON /RL LIMITED /TN "MIRA agent" /TR "\"%CD%\.venv\Scripts\pythonw.exe\" -m mira_agent.main run"
  ```
- Or press Win+R, open `shell:startup`, and add a shortcut to
  `.venv\Scripts\pythonw.exe -m mira_agent.main run`.

## Single .exe (optional)

```powershell
.venv\Scripts\pip install pyinstaller
.venv\Scripts\pyinstaller --onefile --noconsole --name mira-agent src\mira_agent\main.py
```

The file lands in `dist\mira-agent.exe`; use `mira-agent.exe login` once, then point the startup
task at `mira-agent.exe run`. A one-file build unpacks itself on each start, so it starts a
second or two slower than the venv version.

## Remove access

Run `mira-agent logout`, or revoke "Desk PC (agent)" on MIRA's Devices page; the agent stops at
its next reconnect.

## What has been tested

Automated tests (`pytest`) cover the folder allowlist, symlink escapes, write, move and delete
checks. A live run against a real MIRA server (Linux container, Claude scripted because no key
was available) listed a folder, wrote a file and moved one to the trash, each only after approval
in the web app. Not yet tested on real Windows: Recycle Bin behaviour, opening apps, the
Credential Manager, PyInstaller and Task Scheduler steps above.
