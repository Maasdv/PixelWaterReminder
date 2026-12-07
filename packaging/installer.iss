; Inno Setup 6 script. Normally run through build.ps1 (locally or on GitHub Actions):
;     iscc /DAppVersion=1.1.0 packaging\installer.iss
;
; AppId is the same as the 1.0 installer, so this upgrades an existing install
; in place (same folder, same uninstaller entry) instead of installing twice.

#define AppName "Pixel Water Reminder"
#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif
#define AppExe "PixelWaterReminder.exe"
#define TaskName "PixelWaterReminder"
#define Root AddBackslash(SourcePath) + ".."
#define Dist Root + "\dist\PixelWaterReminder"
#define Assets Root + "\build\assets"
#define PowerShell "powershell.exe"
; Single-quoted on purpose: inside an ISPP double-quoted string "" collapses to ",
; which would leave Inno Setup with unbalanced quotes in Parameters.
#define PsArgs '-NoProfile -ExecutionPolicy Bypass -File ""{app}\register_task.ps1""'

[Setup]
AppId={{9F3C2B7A-5D41-4E0B-8A6C-2E7D1B90C4F3}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\PixelWaterReminder
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#Root}\dist
OutputBaseFilename=PixelWaterReminder_Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Icons and images come from build\assets (tools\make_assets.py).
SetupIconFile={#Assets}\app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardImageFile={#Assets}\wizard-large.bmp,{#Assets}\wizard-large@2x.bmp
WizardSmallImageFile={#Assets}\wizard-small.bmp,{#Assets}\wizard-small@2x.bmp
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "dutch"; MessagesFile: "compiler:Languages\Dutch.isl"

[CustomMessages]
english.RegisterTask=Setting up reminders...
dutch.RegisterTask=Herinneringen instellen...
english.ShowReminder=Show a reminder now
dutch.ShowReminder=Nu een herinnering tonen
english.OpenSettings=Open {#AppName} to choose your settings
dutch.OpenSettings={#AppName} openen om je instellingen te kiezen

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; PyInstaller builds are a folder of files; clear the old one so DLLs that a
; newer build no longer needs do not linger. Settings live elsewhere and stay.
Type: filesandordirs; Name: "{app}\_internal"
; 1.0 kept the sound next to the exe; it is now bundled inside _internal.
Type: files; Name: "{app}\notify.wav"

[Dirs]
Name: "{localappdata}\PixelWaterReminder"

[Files]
Source: "{#Dist}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Root}\packaging\register_task.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; The main shortcut opens the settings window.
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:ShowReminder}"; Filename: "{app}\{#AppExe}"; Parameters: "--test"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
; Write settings.json with every option (or add options new in this version).
; Existing values are never changed.
Filename: "{app}\{#AppExe}"; Parameters: "--init-config --quiet"; Flags: runhidden runasoriginaluser
Filename: "{#PowerShell}"; Parameters: "{#PsArgs}"; StatusMsg: "{cm:RegisterTask}"; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Description: "{cm:OpenSettings}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{#PowerShell}"; Parameters: "{#PsArgs} -Unregister"; Flags: runhidden; RunOnceId: "RemoveTask"
Filename: "{sys}\taskkill.exe"; Parameters: "/im {#AppExe} /f"; Flags: runhidden; RunOnceId: "KillPopup"

; Settings in %LOCALAPPDATA%\PixelWaterReminder are kept on uninstall so a
; reinstall remembers them. To remove them too, uncomment:
; [UninstallDelete]
; Type: filesandordirs; Name: "{localappdata}\PixelWaterReminder"
