; Instalador del COMPLEMENTO de luces (Inno Setup 6). Necesita la app ya instalada: copia el
; paquete rkbx_lights en <carpeta de la app>\addons\lights, donde la app lo encuentra al arrancar.
#include "build\defines.iss"
#define MainGuid "DE78B4DE-8944-4BF0-B377-90E16EE6287D"
#define AddonGuid "3001627F-2F7D-4BF1-8146-1FACF8238CD6"

[Setup]
AppId={{{#AddonGuid}}
AppName={#AppName} - Luces
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={code:MainAppDir}
DisableDirPage=yes
DirExistsWarning=no
DisableProgramGroupPage=yes
CreateUninstallRegKey=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename={#AppId}-Luces-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=app.ico
UninstallFilesDir={app}\addons\lights\uninstall

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\src\rkbx_lights\*"; DestDir: "{app}\addons\lights\rkbx_lights"; Excludes: "__pycache__,*.pyc"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "addon_lights.json"; DestDir: "{app}\addons\lights"; DestName: "addon.json"; Flags: ignoreversion

[Code]
function FindMainApp(var Dir: String): Boolean;
var Key: String;
begin
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{#MainGuid}}_is1';
  Result := RegQueryStringValue(HKLM, Key, 'InstallLocation', Dir)
            or RegQueryStringValue(HKCU, Key, 'InstallLocation', Dir);
end;

function MainAppDir(Param: String): String;
begin
  if not FindMainApp(Result) then
    Result := ExpandConstant('{autopf}\{#AppName}');
end;

function InitializeSetup(): Boolean;
var Dir: String;
begin
  Result := FindMainApp(Dir);
  if not Result then
    MsgBox('Instala primero {#AppName}: el complemento de luces se añade a esa aplicación.', mbError, MB_OK);
end;
