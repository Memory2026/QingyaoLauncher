; Inno Setup 脚本：把 dist\MC离线启动器 打包成 Windows 安装程序
; 前置步骤：
;   1) 双击 build_exe.bat，生成 dist\MC离线启动器\（含 MC离线启动器.exe 与 _internal）
;   2) 安装 Inno Setup 6 或 7（官网 https://jrsoftware.org/isdl.php）
;   3) 双击 build_installer.bat，或在 Inno Setup 里打开本文件点 Build -> Compile
;
; 数据与合规说明：
; - 安装包只包含 PyInstaller 产物（程序代码与 Python 运行时），
;   不包含 config.json、instances、.venv，也不包含任何 Mojang 官方游戏文件。
; - 采用 lowest 权限安装到 {localappdata}\Programs，普通用户可写；
;   首次运行生成的 config.json / instances 位于安装目录，卸载程序只删除安装清单内文件，
;   用户运行后产生的配置与实例数据会保留。

#define AppName "MC离线启动器"
#define AppVersion "1.0.0"
#define AppExeName "MC离线启动器.exe"
#define AppPublisher "修竹泽（个人学习项目）"

[Setup]
AppId={{B8F3A7E2-6C4D-4E91-A2B5-7D3F9C1E0A64}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion} (MVP)
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=installer_output
OutputBaseFilename=MC离线启动器-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExeName}

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Files]
Source: "dist\MC离线启动器\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; 注意：此处只打包 PyInstaller 产物目录；config.json / instances / .venv 不在其中。

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\卸载 {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加选项："; Flags: unchecked

[Run]
Filename: "{app}\{#AppExeName}"; Description: "立即启动 {#AppName}"; Flags: nowait postinstall skipifsilent
