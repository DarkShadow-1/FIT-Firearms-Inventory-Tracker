; Inno Setup script for FIT – Firearms Inventory Tracker (Windows installer)
; Build:  iscc /DAppVersion=1.4.0 desktop\installer.iss              (x64: ordinary PCs)
;         iscc /DAppVersion=2.6.0 /DArch=arm64 desktop\installer.iss  (Windows on ARM, FIT 2.6+)

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Arch
  #define Arch "x64"
#endif

[Setup]
AppId={{B1C5DF13-6D92-5437-BF8F-B3AC9EC931C2}
AppName=FIT – Firearms Inventory Tracker
AppVersion={#AppVersion}
AppVerName=FIT {#AppVersion}
AppPublisher=DarkShadow-1
AppPublisherURL=https://github.com/DarkShadow-1/FIT-Firearms-Inventory-Tracker
DefaultDirName={localappdata}\Programs\FIT
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
#if Arch == "arm64"
OutputBaseFilename=FIT-Setup-{#AppVersion}-arm64
#else
OutputBaseFilename=FIT-Setup-{#AppVersion}
#endif
SetupIconFile=fit.ico
UninstallDisplayIcon={app}\FIT.exe
UninstallDisplayName=FIT – Firearms Inventory Tracker
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
#if Arch == "arm64"
ArchitecturesAllowed=arm64
ArchitecturesInstallIn64BitMode=arm64
#else
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\FIT\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; remove files from the previous version before copying the new ones
Type: filesandordirs; Name: "{app}\_internal"
; switching between the x64 and ARM64 builds: their engine and .NET folders differ
Type: filesandordirs; Name: "{app}\pdf-engine"
Type: filesandordirs; Name: "{app}\dotnet"

[Icons]
Name: "{autoprograms}\FIT – Firearms Inventory Tracker"; Filename: "{app}\FIT.exe"
Name: "{autodesktop}\FIT"; Filename: "{app}\FIT.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FIT.exe"; Description: "Start FIT now"; Flags: nowait postinstall skipifsilent
; FIT 4.0's Install now runs this installer quietly with /FITSTART: start FIT again afterwards
Filename: "{app}\FIT.exe"; Flags: nowait; Check: StartAfterUpdate

[Code]
function StartAfterUpdate: Boolean;
begin
  Result := Pos('/FITSTART', UpperCase(GetCmdTail)) > 0;
end;

[Messages]
FinishedLabel=FIT is installed.%n%nYour inventory is kept in %LOCALAPPDATA%\FIT and is not removed if you uninstall FIT.
