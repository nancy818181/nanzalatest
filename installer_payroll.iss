; 2.9.157: Nanza Payroll - the second program. Its own AppId, folder, shortcuts and data (C:\Users\<name>\NanzaPayroll):
; it installs beside Nanza Accounting and never touches it. The version comes from installer.iss (iscc /DMyAppVersion=...).
#define MyAppName "Nanza Payroll"
#ifndef MyAppVersion
  #error Build with iscc /DMyAppVersion=x.y.z installer_payroll.iss
#endif

[Setup]
AppId={{B7B1D6B2-3C1E-4C0B-9C53-6E3C2E0D9A57}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Saber for Audit
VersionInfoVersion={#MyAppVersion}
DefaultDirName={autopf}\Nanza Payroll
DefaultGroupName=Nanza Payroll
DisableProgramGroupPage=yes
OutputDir=installer-output
OutputBaseFilename=NanzaPayrollSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=Assets\nanza.ico
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\nanza.ico
UninstallDisplayName={#MyAppName} {#MyAppVersion}
CloseApplications=yes
RestartApplications=no

[Files]
Source: "dist\NanzaPayroll\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "Assets\nanza.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "Assets\fonts\Amiri-OFL.txt"; DestDir: "{app}\assets\fonts"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Nanza Payroll"; Filename: "{app}\NanzaPayroll.exe"; IconFilename: "{app}\nanza.ico"
Name: "{autodesktop}\Nanza Payroll"; Filename: "{app}\NanzaPayroll.exe"; IconFilename: "{app}\nanza.ico"

[Run]
Filename: "{app}\NanzaPayroll.exe"; Description: "Open Nanza Payroll"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM NanzaPayroll.exe"; Flags: runhidden; RunOnceId: "StopPayroll"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM NanzaPayroll.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(1000);
  Result := '';
end;
