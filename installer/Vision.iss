; Сценарий создания установщика Vision (Inno Setup 6)
#ifndef AppVersion
  #define AppVersion "2.3.2"
#endif

[Setup]
AppId={{8D6B4F7A-9C2D-4A84-9F53-0D7F1B2C2310}
AppName=Vision
AppVersion={#AppVersion}
AppVerName=Vision {#AppVersion}
AppPublisher=Alexandr Ermilin
AppPublisherURL=https://github.com/AlexandrErmilin/Vision
AppSupportURL=https://github.com/AlexandrErmilin/Vision/releases
AppUpdatesURL=https://github.com/AlexandrErmilin/Vision/releases
DefaultDirName={localappdata}\Programs\Vision
DefaultGroupName=Vision
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=Vision_Setup_{#AppVersion}
SetupIconFile=..\assets\vision.ico
UninstallDisplayIcon={app}\Vision.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\Vision\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Vision"; Filename: "{app}\Vision.exe"; IconFilename: "{app}\Vision.exe"
Name: "{autodesktop}\Vision"; Filename: "{app}\Vision.exe"; IconFilename: "{app}\Vision.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Vision.exe"; Description: "{cm:LaunchProgram,Vision}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Vision.exe"; Check: ShouldAutoLaunchSilent; Flags: nowait skipifnotsilent

[Code]
function ShouldAutoLaunchSilent(): Boolean;
var
  i: Integer;
begin
  Result := False;
  for i := 1 to ParamCount do
  begin
    if CompareText(ParamStr(i), '/LAUNCHAFTER') = 0 then
    begin
      Result := True;
      Exit;
    end;
  end;
end;
