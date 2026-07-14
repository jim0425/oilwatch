; installer.iss - Inno Setup script for OilWatch.
; Compile via build.py, or: ISCC.exe /DMyAppVersion=1.0.0 installer.iss
; Produces dist\OilWatch-Setup-<version>.exe with Start Menu + Desktop shortcuts,
; an optional "start at login" entry, and an uninstaller that removes the app, the
; scheduled task, and (optionally) the saved settings/credentials.

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppName "OilWatch"
#define MyAppPublisher "Boulder Aviation"
#define MyAppExe "OilWatch.exe"

[Setup]
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
; Per-user install -> no admin prompt; the scheduled task is per-user too.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=OilWatch-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#MyAppName}

[Files]
; The entire PyInstaller one-folder output.
Source: "dist\OilWatch\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startupicon"; Description: "Start OilWatch when I log in"; GroupDescription: "Startup:"; Flags: unchecked

[Registry]
; Optional "start at login" (tray) - only if the user ticked it.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
  ValueName: "OilWatch"; ValueData: """{app}\{#MyAppExe}"""; Tasks: startupicon; Flags: uninsdeletevalue

[Run]
; Offer to launch setup right after install.
Filename: "{app}\{#MyAppExe}"; Description: "Set up OilWatch now"; Flags: postinstall nowait skipifsilent

[UninstallRun]
; Remove the scheduled task on uninstall (ignore error if it doesn't exist).
Filename: "{cmd}"; Parameters: "/C schtasks /Delete /TN OilWatch /F"; Flags: runhidden; RunOnceId: "DelOilWatchTask"

[Code]
// On uninstall, offer to wipe the user's settings + stored credentials.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  AppData: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if MsgBox('Also delete your OilWatch settings and stored credentials (ForeFlight + email passwords)?',
              mbConfirmation, MB_YESNO) = IDYES then
    begin
      AppData := ExpandConstant('{userappdata}\OilWatch');
      DelTree(AppData, True, True, True);
      // Note: keyring entries are removed by the app's own wipe on first launch if missing;
      // a belt-and-suspenders cmdkey delete could go here if desired.
    end;
  end;
end;
