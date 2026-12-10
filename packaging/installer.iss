; Instalador do Windows Optimizer Pro (Etapa 6B) — Inno Setup 6.
; Gerado por packaging\build.ps1 -Installer (passa /DAppVersion=x.y.z). Entrada: packaging\dist\WindowsOptimizerPro\
;
; Decisões aprovadas (10/12/2026):
; - Instala em Arquivos de Programas (pede administrador uma vez). O app executa o próprio .exe como
;   administrador nas operações aprovadas; numa pasta gravável pelo usuário, outro programa poderia trocá-lo.
; - O app abre como usuário comum, inclusive logo após a instalação (runasoriginaluser).
; - Desinstalar MANTÉM os dados (%LOCALAPPDATA%\WindowsOptimizerPro: histórico, relatórios e a quarentena,
;   que pode ter arquivos ainda restauráveis). Apagar é opcional, com aviso, e o padrão é "Não".
; - WebView2: só verifica e avisa (com o link oficial); não baixa nada sozinho.
; - Atualizar = instalar a versão nova por cima (mesmo AppId); os dados não são tocados.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "Windows Optimizer Pro"
#define AppExe "WindowsOptimizerPro.exe"
#define AppPublisher "JK Systems"
#define WebView2Url "https://developer.microsoft.com/microsoft-edge/webview2/"

[Setup]
AppId={{0CEC3CDC-20B6-489F-80A0-EB1C0646BF2D}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription=Instalador do {#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupIconFile=wop.ico
AppCopyright=© 2026 JK Systems
; marca JK Systems nas telas do instalador (100% e 200% de escala), geradas por brand\make_brand.ps1
WizardImageFile=brand\wizard_large.bmp,brand\wizard_large_200.bmp
WizardSmallImageFile=brand\wizard_small.bmp,brand\wizard_small_200.bmp
WizardImageStretch=no
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir=Output
OutputBaseFilename=WindowsOptimizerPro-Setup-{#AppVersion}
; fecha o app aberto antes de trocar os arquivos (Gerenciador de Reinicialização do Windows)
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"; Flags: unchecked

[InstallDelete]
; numa atualização, remove os arquivos da versão anterior que a nova não usa mais (nunca os dados do usuário)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\WindowsOptimizerPro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir o {#AppName}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
const
  WebView2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function WebView2Installed(): Boolean;
var
  V: String;
begin
  // Mesma verificação documentada pela Microsoft: valor "pv" diferente de vazio e de 0.0.0.0
  Result :=
    (RegQueryStringValue(HKLM64, WebView2Key, 'pv', V) and (V <> '') and (V <> '0.0.0.0')) or
    (RegQueryStringValue(HKLM32, WebView2Key, 'pv', V) and (V <> '') and (V <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, WebView2Key, 'pv', V) and (V <> '') and (V <> '0.0.0.0'));
end;

function InitializeSetup(): Boolean;
var
  ErrorCode: Integer;
begin
  Result := True;
  if not WebView2Installed() then
  begin
    if WizardSilent() then
      Log('WebView2 Runtime não encontrado: o aplicativo não abrirá até ele ser instalado.')
    else if MsgBox('O Microsoft Edge WebView2 Runtime não foi encontrado neste computador.' + #13#10 + #13#10 +
                   'O {#AppName} precisa dele para mostrar a janela. Ele já vem no Windows 11 e nas versões ' +
                   'atualizadas do Windows 10; se faltar, é gratuito e pode ser baixado no site da Microsoft.' + #13#10 + #13#10 +
                   'Deseja abrir a página oficial de download agora? A instalação continua de qualquer forma.',
                   mbConfirmation, MB_YESNO) = IDYES then
      ShellExec('open', '{#WebView2Url}', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
  end;
end;

function DataDir(): String;
begin
  Result := ExpandConstant('{localappdata}\WindowsOptimizerPro');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // Dados ficam por padrão. Na desinstalação silenciosa, nunca são apagados.
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent()) and DirExists(DataDir()) then
  begin
    if MsgBox('Também apagar os dados do {#AppName}?' + #13#10 + #13#10 +
              DataDir() + #13#10 + #13#10 +
              'Isso inclui o histórico de alterações, os relatórios e a QUARENTENA: arquivos que ainda estão ' +
              'na quarentena não poderão mais ser restaurados.' + #13#10 + #13#10 +
              'Escolha "Não" para manter os dados (recomendado se pretende instalar de novo).',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      if not DelTree(DataDir(), True, True, True) then
        MsgBox('Não foi possível apagar tudo em ' + DataDir() + '. Apague a pasta manualmente se quiser.',
               mbError, MB_OK);
    end;
  end;
end;
