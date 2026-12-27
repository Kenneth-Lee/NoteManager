; NoteManager Windows 安装程序（Inno Setup 6）
; 由 installer/build_installer.py 生成 staging 后编译。设计见 docs/windows-installer.md。
; 原则：自带私有 Python，不看、不碰用户的 Python；桌面集成全部交给 nmr desktop install。

#define AppName "NoteManager"
#define AppExe "pythonw.exe"
; 版本：build_installer.py 会用 /DAppVersion=... 传入；没有就用手填的
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{NoteManager-Kenneth-Lee}}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
AppPublisher=Kenneth Lee
AppPublisherURL=https://github.com/Kenneth-Lee/NoteManager
AppSupportURL=https://github.com/Kenneth-Lee/NoteManager/issues
DefaultDirName={localappdata}\Programs\NoteManager
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; 每用户安装，不需要管理员
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=out
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
SetupIconFile=..\notemanager\assets\notemanager.ico
UninstallDisplayIcon={app}\python\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; 用户数据在 %USERPROFILE%\.NoteManager，卸载时默认保留
Uninstallable=yes
CloseApplications=yes

[Languages]
; 简体中文语言文件随仓库携带（installer/ChineseSimplified.isl，维护者 Zhenghan Yang/Kira，
; https://github.com/kira-96/Inno-Setup-Chinese-Simplified-Translation ）：Inno Setup 6.x 的安装包
; 并不自带它，用 compiler: 路径在干净机器 / CI 上会编译失败
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
chinesesimplified.DesktopGroup=桌面集成：
english.DesktopGroup=Desktop Integration:
chinesesimplified.TaskContextMenu=在资源管理器右键菜单加入“用 NoteManager 打开”(.md/.rst/.txt)
english.TaskContextMenu=Add "Open with NoteManager" to Explorer context menu (.md/.rst/.txt)
chinesesimplified.TaskAddToPath=把 nmr 加入当前用户的 PATH（安装程序唯一会改的环境变量）
english.TaskAddToPath=Add nmr to current user PATH (the only environment variable modified)
chinesesimplified.TaskAutoStart=登录时自动启动 NoteManager 后台服务
english.TaskAutoStart=Start NoteManager background daemon automatically at sign-in
chinesesimplified.ConsoleShortcut={#AppName} 控制台
english.ConsoleShortcut={#AppName} Console
chinesesimplified.UninstallShortcut=卸载 {#AppName}
english.UninstallShortcut=Uninstall {#AppName}
chinesesimplified.SettingUpDesktop=正在设置桌面集成…
english.SettingUpDesktop=Configuring desktop integration...

[Tasks]
; 映射到 nmr desktop install 的 feature；勾选状态传给安装后的命令
Name: "desktopicon";  Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:DesktopGroup}"
Name: "contextmenu";  Description: "{cm:TaskContextMenu}"; GroupDescription: "{cm:DesktopGroup}"
Name: "addtopath";    Description: "{cm:TaskAddToPath}"; GroupDescription: "{cm:DesktopGroup}"; Flags: unchecked
Name: "autostart";    Description: "{cm:TaskAutoStart}"; GroupDescription: "{cm:DesktopGroup}"; Flags: unchecked

[Files]
Source: "stage\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs createallsubdirs
Source: "stage\notemanager.ico"; DestDir: "{app}"; Flags: skipifsourcedoesntexist
Source: "..\README.md"; DestDir: "{app}"; DestName: "README.md"; Flags: skipifsourcedoesntexist

[Icons]
; 开始菜单：图形入口（无控制台窗口）
Name: "{group}\{#AppName}"; Filename: "{app}\python\{#AppExe}"; Parameters: "-m notemanager.cli launch"; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\notemanager.ico"
Name: "{group}\{cm:ConsoleShortcut}"; Filename: "{app}\python\nmr.cmd"; Parameters: "status"; WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\notemanager.ico"
Name: "{group}\{cm:UninstallShortcut}"; Filename: "{uninstallexe}"

[Run]
; 安装后用私有解释器做桌面集成（与 pip 用户同一套机制；归属规则见 desktop.py）
Filename: "{app}\python\python.exe"; Parameters: "-m notemanager.cli desktop install --features {code:GetFeatures}"; StatusMsg: "{cm:SettingUpDesktop}"; Flags: runhidden
; 结束页可选“启动 NoteManager”
Filename: "{app}\python\{#AppExe}"; Parameters: "-m notemanager.cli launch"; Description: "{cm:LaunchProgram,{#AppName}}"; WorkingDir: "{%USERPROFILE}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; 只卸载指向本安装的集成（指向别处的 desktop uninstall 会拒绝，加 --force 才删）
Filename: "{app}\python\python.exe"; Parameters: "-m notemanager.cli desktop uninstall --yes --features all"; Flags: runhidden; RunOnceId: "UninstallDesktop"

[UninstallDelete]
; 不删 %USERPROFILE%\.NoteManager（用户数据）

[Code]
// 把勾选的任务拼成 desktop install 的 features 列表
function GetFeatures(Param: string): string;
var
  feats: string;
begin
  feats := '';
  if WizardIsTaskSelected('desktopicon') then feats := feats + 'icon,';
  if WizardIsTaskSelected('contextmenu') then feats := feats + 'context-menu,';
  if WizardIsTaskSelected('addtopath') then feats := feats + 'path,';
  if WizardIsTaskSelected('autostart') then feats := feats + 'startup,';
  if feats = '' then
    Result := 'none'
  else
    Result := Copy(feats, 1, Length(feats) - 1);
end;
