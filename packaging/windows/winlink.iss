; WinLink's Windows installer (Inno Setup 6). Built by .github/workflows/release.yml:
;   iscc /DAppVersion=2026.11.4 packaging\windows\winlink.iss
; Packs dist\WinLink (PyInstaller's folder, with the Deskflow engine in dist\WinLink\deskflow, and Sunshine and
; Moonlight in dist\WinLink\stream).
; Installs for the current user only, so it needs no administrator.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define Root "..\.."

[Setup]
AppId={{8C1F2B7E-4F0B-4C77-9C1E-2B3D5A7E9F11}
AppName=WinLink
AppVersion={#AppVersion}
AppVerName=WinLink {#AppVersion}
AppPublisherURL=https://github.com/AG2M4N/winlink
AppSupportURL=https://github.com/AG2M4N/winlink/issues
DefaultDirName={localappdata}\Programs\WinLink
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#Root}\release
OutputBaseFilename=WinLink-Setup
SetupIconFile={#Root}\assets\WinLink.ico
UninstallDisplayIcon={app}\WinLink.exe
UninstallDisplayName=WinLink
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
; a log in %TEMP% ("Setup Log <date>.txt") every time, so a failed install can be looked into
SetupLogging=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Put WinLink on the desktop"; Flags: unchecked

[InstallDelete]
; an update replaces the whole program, so files from older versions don't linger
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\deskflow"
Type: filesandordirs; Name: "{app}\stream"

[Files]
Source: "{#Root}\dist\WinLink\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\WinLink"; Filename: "{app}\WinLink.exe"
Name: "{autodesktop}\WinLink"; Filename: "{app}\WinLink.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\WinLink.exe"; Description: "Open WinLink"; Flags: nowait postinstall skipifsilent
; an update WinLink installed by itself (silently): start the new WinLink straight away
Filename: "{app}\WinLink.exe"; Flags: nowait; Check: WizardSilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im WinLink.exe"; Flags: runhidden; RunOnceId: "StopWinLink"
; "Open at login" (Settings) and the Send to menu point at this copy: take them away with it
Filename: "{sys}\reg.exe"; Parameters: "delete HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v WinLink /f"; Flags: runhidden; RunOnceId: "NoAutostart"

[UninstallDelete]
Type: files; Name: "{userappdata}\Microsoft\Windows\SendTo\WinLink - *.lnk"

[Code]
{ What "Set up" on the Screens page added to Windows (drivers, a firewall rule) goes too: WinLink asks Windows for
  administrator rights for that, and only if there is anything. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
begin
  if (CurUninstallStep = usUninstall) and not UninstallSilent then
    Exec(ExpandConstant('{app}\WinLink.exe'), '--screen-remove', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

{ Before any file is replaced: end every program running from WinLink's folder (WinLink, its
  Deskflow engine, its Tailscale helper). The updater starts this installer silently just before
  WinLink quits; if one of them was still running, its files couldn't be replaced, the silent
  install gave up ("Rolling back changes") and nothing was updated. Also those in WinLink's folder
  for settings: the Deskflow engine runs from there, and is the same file on the disk (a hard link).
  Only programs in these two: a Deskflow installed on its own is left alone. Asked to close first,
  then ended. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code, I: Integer;
  Script: String;
begin
  Result := '';
  if not DirExists(ExpandConstant('{app}')) then Exit;
  Script := '$d = ''' + ExpandConstant('{app}') + '\'', ''' + ExpandConstant('{userappdata}') + '\WinLink\''; ' +
            'for ($i = 0; $i -lt 40; $i++) { ' +
            '$p = Get-Process | Where-Object { $q = $_.Path; $q -and ($d | Where-Object { $q.StartsWith($_, [StringComparison]::OrdinalIgnoreCase) }) }; ' +
            'if (-not $p) { exit 0 }; ' +
            'if ($i -lt 6) { $p | ForEach-Object { $null = $_.CloseMainWindow() } } ' +
            'else { $p | Stop-Process -Force -ErrorAction SilentlyContinue }; ' +
            'Start-Sleep -Milliseconds 250 }; exit 1';
  for I := 1 to 2 do
    if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
            '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' + Script + '"',
            '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0) then
      Exit;
  Log('Some programs in the WinLink folder were still running; installing anyway.');
end;
