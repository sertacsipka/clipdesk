; ClipDesk Windows kurulum sihirbazı (Inno Setup 6)
; Yönetici izni istemez: kullanıcının kendi klasörüne kurulur.
#define AppVersion GetEnv("CLIPDESK_VERSION")
#if AppVersion == ""
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E1B9B9A-3C2F-4D7E-9A51-0C8D2B7F4A11}
AppName=ClipDesk
AppVersion={#AppVersion}
AppPublisher=ClipDesk katkıda bulunanları
AppPublisherURL=https://github.com/sertacsipka/clipdesk
AppSupportURL=https://github.com/sertacsipka/clipdesk/issues
DefaultDirName={localappdata}\Programs\ClipDesk
DefaultGroupName=ClipDesk
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ClipDesk-{#AppVersion}-Windows-Kurulum
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\ClipDesk.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
LicenseFile=..\LICENSE

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstüne kısayol oluştur"; Flags: unchecked

[Files]
Source: "..\dist\ClipDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\ClipDesk"; Filename: "{app}\ClipDesk.exe"
Name: "{userdesktop}\ClipDesk"; Filename: "{app}\ClipDesk.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ClipDesk.exe"; Description: "ClipDesk'i başlat"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Kullanıcı verileri (%LOCALAPPDATA%\ClipDesk) bilerek silinmez; Ayarlar'dan yedek alınabilir.
Type: filesandordirs; Name: "{app}"
