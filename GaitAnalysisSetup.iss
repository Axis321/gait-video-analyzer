#define AppName "Gait Video Analyzer"
#define AppVersion "0.2.0"
#define AppExe "GaitAnalysisClinician.exe"

[Setup]
AppId={{FF17BFE8-3B92-4F1F-9A2D-850A12214823}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Gait Video Analyzer Project
DefaultDirName={autopf}\Gait Video Analyzer
DefaultGroupName={#AppName}
OutputDir=dist\installer
OutputBaseFilename=GaitVideoAnalyzerSetup-x64
UninstallDisplayIcon={app}\{#AppExe}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: postinstall nowait skipifsilent
