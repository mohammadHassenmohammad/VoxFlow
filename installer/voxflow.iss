; VoxFlow Windows Installer Script (Inno Setup 6)
; Build with: "C:\Users\...\AppData\Local\Programs\Inno Setup 6\ISCC.exe" installer\voxflow.iss

#define MyAppName "VoxFlow"
#define MyAppTitle "VoxFlow - AI Voice Typing"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "VoxFlow"
#define MyAppExeName "VoxFlow.exe"

[Setup]
AppId={{8F9B3C4E-6D12-4F55-9A38-7A2E9C100001}
AppName={#MyAppTitle}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir=..\dist\installer
OutputBaseFilename=VoxFlow-Setup-{#MyAppVersion}
SetupIconFile=..\assets\icons\voxflow.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
AppMutex=Local\VoxFlowDaemonSingleton
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "Launch VoxFlow minimized when signing in to Windows (optional)"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\VoxFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppTitle}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppTitle}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Optional startup entry — OFF by default; launches the tiny ~18 MB wake-on-key daemon
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyAppName}"; ValueData: """{app}\{#MyAppExeName}"" --daemon"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppTitle, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
