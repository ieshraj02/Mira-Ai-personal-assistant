; MIRA for Windows: one setup file with the server, its database and the desktop app.
; Built by .github/workflows/release.yml:  iscc /DAppVersion=1.2.3 /DBundle=..\..\build\bundle mira.iss
; Installs for the current user only (no admin prompt). Personal data stays in %LOCALAPPDATA%\MIRA.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Bundle
  #define Bundle "..\..\build\bundle"
#endif

[Setup]
AppId={{7BE17B27-F778-4BC4-9E37-20AA61BC3FB3}
AppName=MIRA
AppVersion={#AppVersion}
AppPublisher=MIRA
AppPublisherURL=https://github.com/ieshraj02/Mira-Ai-personal-assistant
DefaultDirName={localappdata}\Programs\MIRA
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\build
OutputBaseFilename=MIRA-Setup
SetupIconFile=..\..\desktop\src-tauri\icons\icon.ico
UninstallDisplayIcon={app}\MIRA.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Messages]
WelcomeLabel2=This installs MIRA, your voice-first AI assistant, on this computer.%n%nEverything runs on this PC. You can talk to MIRA without any API keys: it downloads a free built-in model and free voices the first time it starts. Add a Gemini or Claude key later for much better answers.

[Tasks]
Name: "ollama"; Description: "Install Ollama for the free built-in AI model (about 1 GB download, recommended)"; Check: OllamaMissing
Name: "startup"; Description: "Start MIRA when I sign in to Windows"
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\MIRA"; Filename: "{app}\MIRA.exe"
Name: "{autoprograms}\MIRA server (start)"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launcher.py"""; WorkingDir: "{app}"; IconFilename: "{app}\MIRA.exe"
Name: "{autoprograms}\MIRA server (stop)"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launcher.py"" stop"; WorkingDir: "{app}"; IconFilename: "{app}\MIRA.exe"
Name: "{autodesktop}\MIRA"; Filename: "{app}\MIRA.exe"; Tasks: desktopicon
Name: "{userstartup}\MIRA server"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launcher.py"""; WorkingDir: "{app}"; Tasks: startup

[Run]
Filename: "{tmp}\OllamaSetup.exe"; Parameters: "/VERYSILENT /NORESTART /SUPPRESSMSGBOXES"; StatusMsg: "Installing Ollama (free built-in model)..."; Tasks: ollama; Check: OllamaDownloaded
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\launcher.py"""; WorkingDir: "{app}"; StatusMsg: "Starting MIRA..."; Flags: nowait runhidden
Filename: "{app}\MIRA.exe"; Description: "Open MIRA"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: """{app}\launcher.py"" stop"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; RunOnceId: "StopMira"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\python"

[Code]
var
  DownloadPage: TDownloadWizardPage;

function OllamaMissing: Boolean;
begin
  Result := not FileExists(ExpandConstant('{localappdata}\Programs\Ollama\ollama.exe'));
end;

function OllamaDownloaded: Boolean;
begin
  Result := FileExists(ExpandConstant('{tmp}\OllamaSetup.exe'));
end;

function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  Result := True;
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), 'Downloading Ollama from ollama.com...', @OnDownloadProgress);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpReady) and WizardIsTaskSelected('ollama') then
  begin
    DownloadPage.Clear;
    DownloadPage.Add('https://ollama.com/download/OllamaSetup.exe', 'OllamaSetup.exe', '');
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
      except
        if not DownloadPage.AbortedByUser then
          SuppressibleMsgBox('Ollama could not be downloaded (' + GetExceptionMessage + '). MIRA will still install; you can get Ollama later from ollama.com.', mbInformation, MB_OK, IDOK);
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;
