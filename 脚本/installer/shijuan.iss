; ============================================================================
; 拾卷 (Shijuan) Windows Inno Setup 6 安装脚本 (Phase 5 · T5.3)
; 编译示例:
;   ISCC.exe /DMyAppVersion=2.8.0 /DSourceDir=..\..\dist\拾卷 shijuan.iss
; ============================================================================

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

#ifndef SourceDir
  #define SourceDir "..\..\dist\拾卷"
#endif

#ifndef OutputDir
  #define OutputDir "..\..\dist\installers"
#endif

; EditionSuffix: 公开版为空 ("")，本机全功能版为 "-local"
#ifndef EditionSuffix
  #define EditionSuffix ""
#endif

; ExtraExcludes: 默认按公开版口径剔除 站点适配_本地 与内置 站点配置.json (防手滑泄露私有适配器与站点模板)
#ifndef ExtraExcludes
  #define ExtraExcludes ",站点适配_本地\*,_internal\站点适配_本地\*,站点配置.json,_internal\站点配置.json"
#endif

#define MyAppName "拾卷"
#define MyAppNameEn "Shijuan"
#define MyAppPublisher "Shijuan Project"
#define MyAppURL "https://github.com/HHH-SABER/shijuan"
#define MyAppExeName "拾卷.exe"

[Setup]
; 固定 AppId，确保覆盖升级时不产生重复卸载条目
AppId={{8F6C4B2A-7D31-4E9B-9C52-4A7E2D1B8F05}}
AppName={#MyAppName} ({#MyAppNameEn})
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
; 默认按当前用户安装（免 UAC 管理员弹窗），并允许安装向导切换为“为所有用户安装”
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\{#MyAppNameEn}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=..\..\LICENSE
SetupIconFile=..\图标.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} ({#MyAppNameEn})
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
OutputDir={#OutputDir}
OutputBaseFilename=shijuan-v{#MyAppVersion}-x64{#EditionSuffix}-setup

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Default.isl,ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.LaunchProgram=Launch Shijuan
english.CreateDesktopIcon=Create a &desktop shortcut
english.KeepUserDataNote=Uninstalling only removes program files; your downloaded books and personal configs remain intact.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
; PyInstaller --onedir 全量产物（排除构建期意外残留的用户数据、网站清单与重复标记；公开版同步排除 站点适配_本地）
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "抓取结果\*,*.checkpoint.json,网站清单.txt,便携模式.flag,installed.flag,安装模式.flag{#ExtraExcludes}"
; 写入安装模式标记，驱动 _path_utils.is_installed_mode() 走 %LOCALAPPDATA% 与 Documents\拾卷
Source: "installed.flag"; DestDir: "{app}"; DestName: "installed.flag"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram}"; Flags: nowait postinstall skipifsilent
