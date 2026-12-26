; Setup program (Inno Setup 6): iscc /DVersion=0.2.0 packaging\setup.iss
; LZMA over all files together, about half the size of the zip. Installs for the current user
; without administrator rights; the folder of an unzipped copy can be chosen, then its
; scheduled tasks keep working.
#ifndef Version
  #error Version is missing
#endif

[Setup]
AppId={{7C3B0D0E-52A5-4E0B-9C0B-6E6B7F0C1A52}
AppName=tidyppt-station
AppVersion={#Version}
AppVerName=tidyppt-station {#Version}
AppPublisherURL=https://github.com/tony2015116/tidyppt-station
DefaultDirName={localappdata}\Programs\tidyppt-station
DisableProgramGroupPage=yes
DisableDirPage=no
DirExistsWarning=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=src\tidyppt_station\icon.ico
UninstallDisplayIcon={app}\tidyppt-station.exe
CloseApplications=yes
Compression=lzma2/ultra64
SolidCompression=yes
LZMANumBlockThreads=1
SourceDir=..
OutputDir=.
OutputBaseFilename=tidyppt-station-setup
WizardStyle=modern

; Inno Setup brings no Chinese; these are the texts of the pages shown.
[Messages]
SetupAppTitle=安装
SetupWindowTitle=安装 %1
UninstallAppTitle=卸载
UninstallAppFullTitle=卸载 %1
ConfirmUninstall=要卸载 %1 吗？站点、密码等设置和已下载的数据会保留。
UninstalledAll=%1 已卸载。
UninstallStatusLabel=正在卸载 %1，请稍候。
WizardUninstalling=卸载
StatusUninstalling=正在卸载 %1...
ButtonBack=< 上一步(&B)
ButtonNext=下一步(&N) >
ButtonInstall=安装(&I)
ButtonCancel=取消
ButtonFinish=完成(&F)
ButtonBrowse=浏览(&B)...
ButtonWizardBrowse=浏览(&R)...
ButtonOK=确定
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonNewFolder=新建文件夹(&M)
ClickNext=点“下一步”继续，点“取消”退出。
BrowseDialogTitle=选择文件夹
BrowseDialogLabel=选择一个文件夹，然后点“确定”。
WizardSelectDir=安装到哪里
SelectDirDesc=[name] 安装到哪个文件夹？
SelectDirLabel3=程序会安装到下面的文件夹。以前解压过 zip 的，请选原来的文件夹，定时任务就能继续使用。
SelectDirBrowseLabel=点“下一步”继续。要换文件夹，点“浏览”。
DiskSpaceGBLabel=至少需要 [gb] GB 磁盘空间。
DiskSpaceMBLabel=至少需要 [mb] MB 磁盘空间。
WizardSelectTasks=附加任务
SelectTasksDesc=还要做什么？
SelectTasksLabel2=选好后点“下一步”。
WizardReady=准备安装
ReadyLabel1=可以开始把 [name] 安装到这台电脑了。
ReadyLabel2a=点“安装”开始，要修改请点“上一步”。
ReadyLabel2b=点“安装”开始。
ReadyMemoDir=安装到：
ReadyMemoTasks=附加任务：
WizardPreparing=正在准备安装
PreparingDesc=正在准备安装 [name]。
ApplicationsFound=下面的程序正在使用要更新的文件，建议让安装程序关闭它们。
ApplicationsFound2=下面的程序正在使用要更新的文件，建议让安装程序关闭它们，装好后再打开。
CloseApplications=自动关闭这些程序(&A)
DontCloseApplications=不关闭(&D)
WizardInstalling=正在安装
InstallingLabel=正在安装 [name]，请稍候。
StatusExtractFiles=正在解压文件...
StatusCreateIcons=正在创建快捷方式...
FinishedHeadingLabel=[name] 安装完成
FinishedLabelNoIcons=[name] 已经装好。
FinishedLabel=[name] 已经装好，可以从开始菜单打开。
ClickFinish=点“完成”退出。
RunEntryExec=打开 %1
ExitSetupTitle=退出安装
ExitSetupMessage=还没有装完，现在退出就不会安装。要退出吗？

[Tasks]
Name: desktopicon; Description: "在桌面创建快捷方式"

; The libraries and versions of an earlier program; nothing of the user's is in them.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "dist\tidyppt-station\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\测定站一站式软件"; Filename: "{app}\tidyppt-station.exe"
Name: "{userdesktop}\测定站一站式软件"; Filename: "{app}\tidyppt-station.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\tidyppt-station.exe"; Description: "打开测定站一站式软件"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\app"
