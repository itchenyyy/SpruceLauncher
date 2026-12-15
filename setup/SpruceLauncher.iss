#define ProductName "云杉启动器"
#define ProductVersion Trim(FileRead(FileOpen(SourcePath + "..\version.txt")))
#define AppExe "SpruceLauncher.exe"

[Setup]
AppId={{93593A69-E8EF-4F24-B235-FC9A25BF6A17}
AppName={#ProductName}
AppVersion={#ProductVersion}
AppVerName={#ProductName} {#ProductVersion}
VersionInfoVersion={#ProductVersion}.0
VersionInfoDescription={#ProductName} 安装程序
VersionInfoProductName=Spruce Launcher
VersionInfoProductVersion={#ProductVersion}.0
DefaultDirName={localappdata}\Programs\SpruceLauncher
DefaultGroupName={#ProductName}
DisableProgramGroupPage=yes
DisableDirPage=no
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern dynamic
Compression=lzma2
SolidCompression=yes
SetupIconFile=..\web\spruce.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#ProductName} {#ProductVersion}
OutputDir=..\dist
OutputBaseFilename=SpruceLauncher-Setup-{#ProductVersion}-x64
RestartApplications=no
CloseApplicationsFilter={#AppExe}

[Languages]
Name: "zhcn"; MessagesFile: "ChineseSimplified.isl"

[Messages]
WelcomeLabel1=欢迎安装云杉启动器
WelcomeLabel2=本向导将为当前 Windows 用户安装 [name/ver]。%n%n安装包包含启动器和使用说明。游戏、模组和 Java 可在启动器中按需下载。%n%n如果电脑尚未安装 Microsoft Edge WebView2，安装程序将联网补装该运行时。
FinishedLabel=云杉启动器已安装。你可以从开始菜单打开它，在「下载」中选择游戏版本，或在「模组」中浏览在线模组。
ConfirmUninstall=确定卸载 %1 吗？%n%n卸载将移除启动器及其快捷方式。游戏、存档、模组和个人设置将保留。

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式"

[Files]
Source: "MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
Source: "..\dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; DestName: "使用说明.txt"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "ChineseSimplified.LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#ProductName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{group}\使用说明"; Filename: "{app}\使用说明.txt"
Name: "{userdesktop}\{#ProductName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Description: "启动云杉启动器"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebViewKey = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function RuntimePresent(Root: Integer): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, WebViewKey, 'pv', Version) and
    (Version <> '') and (Version <> '0.0.0.0');
end;

function WebViewInstalled: Boolean;
begin
  Result := RuntimePresent(HKLM32) or RuntimePresent(HKCU32) or RuntimePresent(HKLM64);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  if WebViewInstalled then
  begin
    Log('Using existing WebView2 Runtime');
    Exit;
  end;
  WizardForm.PreparingLabel.Caption := '正在联网安装 Microsoft Edge WebView2 运行时，请稍候…';
  ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
  if not Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install',
      '', SW_HIDE, ewWaitUntilTerminated, Code) or not WebViewInstalled then
    Result := '未能安装 Microsoft Edge WebView2。请检查网络，或从微软安装 WebView2 运行时后重试。错误码 ' + IntToStr(Code);
end;
