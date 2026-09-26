#define MyAppName "Viral Radar"
#define MyAppVersion "0.15.0"
#define MyAppPublisher "Viral Radar"
#define MyAppExeName "ViralRadar.exe"

[Setup]
AppId={{92C7EDB3-6976-4F53-A32A-3944C89413D8}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\ViralRadar
DefaultGroupName=Viral Radar
DisableProgramGroupPage=yes
OutputDir=output
OutputBaseFilename=ViralRadar-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
UninstallDisplayName=Viral Radar
CloseApplications=yes
RestartApplications=no

[Types]
Name: "quick"; Description: "Instalación rápida (recomendada)"
Name: "custom"; Description: "Instalación personalizada"; Flags: iscustom

[Components]
Name: "app"; Description: "Viral Radar"; Types: quick custom; Flags: fixed
Name: "runtime"; Description: "Runtime de IA integrada (llama.cpp)"; Types: quick

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Files]
Source: "..\dist\ViralRadar\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: app
Source: "..\runtime\*"; DestDir: "{app}\runtime"; Excludes: "README.txt"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: runtime

[Icons]
Name: "{autoprograms}\Viral Radar"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\Viral Radar"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir Viral Radar"; Flags: nowait postinstall skipifsilent

[Code]
function RuntimePresent(): Boolean;
begin
  Result := FileExists(
    ExpandConstant('{src}\..\runtime\llama-server.exe')
  );
end;

procedure InitializeWizard();
begin
  WizardForm.TypesCombo.Items[0] :=
    'Instalación rápida (recomendada)';
  WizardForm.TypesCombo.Items[1] :=
    'Instalación personalizada';
end;
