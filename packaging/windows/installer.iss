; Vacation Editor's Windows installer (Inno Setup 6). Packs build\windows\VacationEditor\ (from
; packaging/build.sh windows) into build\VacationEditor-<version>-setup.exe:
;   iscc /DVERSION=0.1.0 packaging\windows\installer.iss
; Installs for the current user only (no administrator prompt) into %LOCALAPPDATA%\Programs\Vacation Editor,
; with a Start-menu shortcut. Unsigned in v1, so Windows SmartScreen shows "unknown publisher".
; Trips, settings and Setup's downloads live in %LOCALAPPDATA%\VacationEditor and vlogs in Videos\Vacation Edit:
; uninstalling keeps them, and offers to remove the 4.5 GB of CUDA libraries and speech model.

#ifndef VERSION
  #define VERSION "0.0.0"
#endif
#define SRC "..\..\build\windows\VacationEditor"

[Setup]
AppId={{6C2B7E0A-5F0B-4C55-9E3B-3B8C9A1D7E21}
AppName=Vacation Editor
AppVersion={#VERSION}
AppPublisher=Vacation Editor
AppPublisherURL=https://github.com/cedricgaralde/vacation-editor
DefaultDirName={autopf}\Vacation Editor
DefaultGroupName=Vacation Editor
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\build
OutputBaseFilename=VacationEditor-{#VERSION}-setup
SetupIconFile=..\icons\vacation-editor.ico
UninstallDisplayIcon={app}\VacationEditor.exe
LicenseFile=..\..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "{#SRC}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Vacation Editor"; Filename: "{app}\VacationEditor.exe"
Name: "{group}\Uninstall Vacation Editor"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Vacation Editor"; Filename: "{app}\VacationEditor.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\VacationEditor.exe"; Description: "Open Vacation Editor"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Python writes compiled caches next to the pipeline at run time
Type: filesandordirs; Name: "{app}\pipeline\__pycache__"
Type: filesandordirs; Name: "{app}\python"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Runtime: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Runtime := ExpandConstant('{localappdata}\VacationEditor\runtime');
    if DirExists(Runtime) and (not UninstallSilent) then
      if MsgBox('Also remove the CUDA libraries and speech model that Vacation Editor downloaded (about 4.5 GB)?' + #13#10 + #13#10 +
                'Your trips, settings and finished vlogs are kept either way.', mbConfirmation, MB_YESNO) = IDYES then
        DelTree(Runtime, True, True, True);
  end;
end;
