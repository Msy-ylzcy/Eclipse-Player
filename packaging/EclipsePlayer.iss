#ifndef AppVersion
  #define AppVersion "0.2.0"
#endif

#define AppName "Eclipse Player"
#define AppExeName "EclipsePlayer.exe"
#define AppPublisher "Msy-ylzcy"
#define AppURL "https://github.com/Msy-ylzcy/Eclipse-Player"
#define AppProgId "EclipsePlayer.Media"

[Setup]
AppId={{A7E9D4F2-5B1E-4C93-9E2B-81D6F5A20C41}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
SetupIconFile=..\assets\eclipse.ico
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName}
WizardStyle=modern dynamic
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist\installer
OutputBaseFilename=EclipsePlayer-{#AppVersion}-win64-setup
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "openwith"; Description: "Add Eclipse Player to Windows right-click ""Open with"" menu (recommended)"; GroupDescription: "Windows Integration:"
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional Shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\EclipsePlayer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD-PARTY-LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
; Applications\EclipsePlayer.exe
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExeName}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey; Tasks: openwith
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExeName}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"",0"; Tasks: openwith
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExeName}\shell\open"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Tasks: openwith
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExeName}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" ""%1"""; Tasks: openwith

; ProgID
Root: HKA; Subkey: "Software\Classes\{#AppProgId}"; ValueType: string; ValueName: ""; ValueData: "Eclipse Player Media File"; Flags: uninsdeletekey; Tasks: openwith
Root: HKA; Subkey: "Software\Classes\{#AppProgId}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"",0"; Tasks: openwith
Root: HKA; Subkey: "Software\Classes\{#AppProgId}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" ""%1"""; Tasks: openwith

; Windows Default Apps Capabilities
Root: HKA; Subkey: "Software\EclipsePlayer\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "{#AppName}"; Flags: uninsdeletekey; Tasks: openwith
Root: HKA; Subkey: "Software\EclipsePlayer\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Lightweight local Windows video player powered by libmpv."; Tasks: openwith
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "EclipsePlayer"; ValueData: "Software\EclipsePlayer\Capabilities"; Flags: uninsdeletevalue; Tasks: openwith

; Register supported media extensions in Open With (never overrides existing default apps)
#define RegisterExt(str Ext) \
  "Root: HKA; Subkey: ""Software\Classes\Applications\" + AppExeName + "\SupportedTypes""; ValueType: string; ValueName: """ + Ext + """; ValueData: """"; Tasks: openwith" + NewLine + \
  "Root: HKA; Subkey: ""Software\EclipsePlayer\Capabilities\FileAssociations""; ValueType: string; ValueName: """ + Ext + """; ValueData: """ + AppProgId + """; Tasks: openwith" + NewLine + \
  "Root: HKA; Subkey: ""Software\Classes\" + Ext + "\OpenWithProgids""; ValueType: string; ValueName: """ + AppProgId + """; ValueData: """"; Flags: uninsdeletevalue; Tasks: openwith" + NewLine + \
  "Root: HKA; Subkey: ""Software\Classes\SystemFileAssociations\" + Ext + "\OpenWithList\" + AppExeName + """; Flags: uninsdeletekey; Tasks: openwith" + NewLine

#emit RegisterExt(".mp4")
#emit RegisterExt(".mkv")
#emit RegisterExt(".avi")
#emit RegisterExt(".mov")
#emit RegisterExt(".flv")
#emit RegisterExt(".webm")
#emit RegisterExt(".ts")
#emit RegisterExt(".m4v")
#emit RegisterExt(".wmv")
#emit RegisterExt(".rmvb")
#emit RegisterExt(".mpg")
#emit RegisterExt(".mpeg")
#emit RegisterExt(".3gp")
#emit RegisterExt(".mp3")
#emit RegisterExt(".flac")
#emit RegisterExt(".wav")
#emit RegisterExt(".m4a")
#emit RegisterExt(".ogg")
#emit RegisterExt(".opus")

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
