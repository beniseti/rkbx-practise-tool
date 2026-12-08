; Instalador de la app de práctica (Inno Setup 6). Se genera con packaging\build.bat.
; Nombre y versión: src\rkbx_practice\branding.py (build.bat los copia a build\defines.iss).
#include "build\defines.iss"
; Identificador fijo del programa en Windows: NO cambiarlo entre versiones (si no, Windows lo
; trataría como otro programa). El complemento de luces lo usa para encontrar la carpeta.
#define MainGuid "DE78B4DE-8944-4BF0-B377-90E16EE6287D"

[Setup]
AppId={{{#MainGuid}}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Se puede instalar para todos (Archivos de programa) o solo para el usuario actual
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename={#AppId}-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Icono del instalador (generado con packaging\make_icon.py; el .exe de la app lo lleva por el .spec)
SetupIconFile=app.ico
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppName}.exe

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "dist\{#AppId}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

; Al desinstalar se borran los complementos instalados dentro de la carpeta del programa.
; Los ajustes (%APPDATA%) y las grabaciones (Música) del usuario NO se tocan.
[UninstallDelete]
Type: filesandordirs; Name: "{app}\addons"
