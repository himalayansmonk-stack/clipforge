#ifndef StageDir
  #error StageDir is required
#endif
#ifndef BuildDir
  #error BuildDir is required
#endif

[Setup]
AppId={{FD2C7B21-318E-41CE-A207-B4BA935109EA}
AppName=ClipForge
AppVersion=0.5.0-beta.1
AppVerName=ClipForge 0.5.0-beta.1
AppPublisher=himalayansmonk-stack
AppPublisherURL=https://github.com/himalayansmonk-stack/clipforge
AppSupportURL=https://github.com/himalayansmonk-stack/clipforge/issues
AppUpdatesURL=https://github.com/himalayansmonk-stack/clipforge/releases
DefaultDirName={localappdata}\Programs\ClipForge
DefaultGroupName=ClipForge
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
DisableProgramGroupPage=yes
OutputDir={#BuildDir}\output
OutputBaseFilename=ClipForge-0.5.0-beta.1-windows-x64-setup
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\ClipForge.exe
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\ClipForge"; Filename: "{app}\ClipForge.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\ClipForge"; Filename: "{app}\ClipForge.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\ClipForge.exe"; Description: "Open ClipForge"; Flags: nowait postinstall skipifsilent; Check: RuntimesReady

[UninstallRun]
Filename: "{app}\ClipForge.exe"; Parameters: "--stop"; Flags: runhidden waituntilterminated skipifdoesntexist; RunOnceId: StopClipForge

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\bin"
Type: filesandordirs; Name: "{app}\licenses"
Type: files; Name: "{app}\setup-runtime.log"
Type: files; Name: "{app}\runtime-ready.json"

[Code]
type
  TRuntime = record
    Name: String;
    URL: String;
    Archive: String;
    SHA256: String;
  end;
var
  Runtimes: array of TRuntime;
  DownloadPage: TDownloadWizardPage;
  RuntimeCache: String;
  Downloaded: Boolean;
  ProvisionFailed: Boolean;

#include BuildDir + "\RuntimeDownloads.iss"

procedure InitializeWizard;
begin
  AddRuntimes;
  RuntimeCache := ExpandConstant('{param:RUNTIMECACHE|}');
  DownloadPage := CreateDownloadPage('Installing private runtimes',
    'Setup downloads and verifies Python, FFmpeg and Node.js automatically. Internet is required.', nil);
  WizardForm.WelcomeLabel2.Caption := 'Install ClipForge for this Windows user.' + #13#10 + #13#10 +
    'Setup installs private copies of Python, FFmpeg and Node.js automatically. No separate setup is needed. Internet access is required during installation.' + #13#10 + #13#10 +
    'Projects are stored separately in your local application data folder and are kept when you update or uninstall.';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var I: Integer; ArchivePath: String;
begin
  Result := True;
  if (CurPageID <> wpReady) or Downloaded then Exit;
  if RuntimeCache <> '' then begin
    for I := 0 to GetArrayLength(Runtimes) - 1 do begin
      ArchivePath := AddBackslash(RuntimeCache) + Runtimes[I].Archive;
      if not FileExists(ArchivePath) then RaiseException('Missing runtime archive: ' + Runtimes[I].Archive);
      if CompareText(GetSHA256OfFile(ArchivePath), Runtimes[I].SHA256) <> 0 then
        RaiseException('Runtime checksum mismatch: ' + Runtimes[I].Name);
    end;
  end else begin
    DownloadPage.Clear;
    for I := 0 to GetArrayLength(Runtimes) - 1 do
      DownloadPage.Add(Runtimes[I].URL, Runtimes[I].Archive, Runtimes[I].SHA256);
    DownloadPage.Show;
    try
      DownloadPage.Download;
    finally
      DownloadPage.Hide;
    end;
    RuntimeCache := ExpandConstant('{tmp}');
  end;
  Downloaded := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Code: Integer;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\ClipForge.exe')) then begin
    if not Exec(ExpandConstant('{app}\ClipForge.exe'), '--stop', '', SW_HIDE, ewWaitUntilTerminated, Code) then
      Result := 'Close ClipForge before installing this update.'
    else if Code <> 0 then Result := 'ClipForge is still stopping. Close it and retry setup.';
  end;
end;

function RuntimesReady: Boolean;
begin
  Result := not ProvisionFailed and FileExists(ExpandConstant('{app}\runtime-ready.json'));
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if ProvisionFailed then Result := 8;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var Code: Integer;
begin
  if CurStep = ssPostInstall then begin
    ProvisionFailed := True;
    WizardForm.StatusLabel.Caption := 'Configuring private Python, FFmpeg and Node.js runtimes...';
    if not Exec(ExpandConstant('{app}\ClipForge.exe'), '--provision "' + RuntimeCache + '"',
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) then
      RaiseException('Could not configure ClipForge runtimes. Re-run setup.')
    else if Code <> 0 then
      RaiseException('Runtime setup failed. See ' + ExpandConstant('{app}\setup-runtime.log') + ' and re-run setup.');
    ProvisionFailed := False;
  end;
end;
