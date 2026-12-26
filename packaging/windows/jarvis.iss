; Inno Setup script: builds JARVIS-Setup.exe from the PyInstaller folder.
;   iscc /DAppVersion=0.2.0 packaging\windows\jarvis.iss
; Per-user install: no admin rights needed, nothing installed system-wide.
; JARVIS itself refuses to run as administrator.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef DistDir
  #define DistDir "..\..\apps\desktop\dist\jarvis-desktop"
#endif

[Setup]
AppId={{6C1F2B9E-3D2A-4E7B-9A51-0C5E2F7A9B13}
AppName=JARVIS
AppVersion={#AppVersion}
AppPublisher=JARVIS (open source)
DefaultDirName={localappdata}\Programs\JARVIS
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\apps\desktop\dist
OutputBaseFilename=JARVIS-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\JARVIS.exe
SetupIconFile=jarvis.ico
AppCopyright=MIT licence
VersionInfoDescription=JARVIS installer
VersionInfoProductName=JARVIS
AppPublisherURL=https://github.com/ampfibi1/Jarvis
AppSupportURL=https://github.com/ampfibi1/Jarvis/blob/main/docs/INSTALL.md
VersionInfoVersion={#AppVersion}
CloseApplications=yes

[InstallDelete]
; The libraries and the browser app of the version before. Files that the new one no longer
; has would stay for ever, and Python could load an old library next to the new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\JARVIS"; Filename: "{app}\JARVIS.exe"
Name: "{autodesktop}\JARVIS"; Filename: "{app}\JARVIS.exe"

[Registry]
; Start JARVIS (minimized) when this user signs in. Removed on uninstall.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "JARVIS"; ValueData: """{app}\JARVIS.exe"" --minimized"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\JARVIS.exe"; Description: "Open JARVIS now"; Flags: nowait postinstall; Check: not Unseen
; An update that JARVIS installed by itself: it comes back the way it starts at sign-in.
Filename: "{app}\JARVIS.exe"; Parameters: "--minimized"; Flags: nowait; Check: Unseen

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM JARVIS.exe /F"; Flags: runhidden; RunOnceId: "StopJarvis"
Filename: "{sys}\taskkill.exe"; Parameters: "/IM jarvis-desktop.exe /F"; Flags: runhidden; RunOnceId: "StopJarvisCli"

[Code]
// As administrator JARVIS would start as administrator too, and refuse; or, with the password
// of somebody else, it would be installed for that person. Say so before anything is copied.
function InitializeSetup(): Boolean;
begin
  Result := not IsAdmin or (ExpandConstant('{param:ASADMIN|no}') = 'yes'); // our own tests
  if not Result then
    SuppressibleMsgBox('Setup was opened as administrator. JARVIS does not need that, and does ' +
      'not run that way.' + #13#10#13#10 + 'Close this and open JARVIS-Setup.exe with a normal ' +
      'double-click. If this message comes again, this Windows account runs everything as ' +
      'administrator: use a normal account.', mbInformation, MB_OK, IDOK);
end;

function Unseen(): Boolean;
begin
  Result := ExpandConstant('{param:UNSEEN|no}') = 'yes'; // see update.py
end;

// Updating while JARVIS runs (it starts at sign-in) would leave files locked.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM JARVIS.exe /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM jarvis-desktop.exe /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(500);
  Result := '';
end;
