; 拾卷 Inno Setup 简体中文语言补充包 (叠加于 compiler:Default.isl 之上)
; 保证在任何 Inno Setup 6 安装环境及 GitHub Actions Runner 下均零缺失键报错。

[LangOptions]
LanguageName=简体中文
LanguageID=$0804
LanguageCodePage=0

[Messages]
SetupAppTitle=安装 - %1
SetupWindowTitle=安装 - %1
UninstallAppTitle=卸载
UninstallAppFullTitle=卸载 %1
ButtonBack=< 上一步(&B)
ButtonNext=下一步(&N) >
ButtonInstall=安装(&I)
ButtonFinish=完成(&F)
ButtonCancel=取消
ButtonBrowse=浏览(&R)...
WizardWelcome=欢迎使用 [name] 安装向导
WelcomeLabel1=欢迎使用 [name] 安装向导
WelcomeLabel2=本向导将在您的计算机上安装 [name/ver]。%n%n建议您在继续之前关闭正在运行的拾卷窗口。
WizardSelectDir=选择目标位置
SelectDirDesc=您想将 [name] 安装在什么地方？
SelectDirLabel3=安装程序将把 [name] 安装到下列文件夹中。
WizardSelectTasks=选择附加任务
SelectTasksDesc=您想要安装程序执行哪些附加任务？
WizardReady=准备安装
ReadyLabel1=安装程序现在准备开始在您的计算机上安装 [name]。
WizardInstalling=正在安装
InstallingLabel=安装程序正在将 [name] 安装到您的计算机上，请稍候。
WizardFinished=安装完成
FinishedHeadingLabel=[name] 安装向导已完成
FinishedLabelNoIcons=安装程序已在您的计算机上安装了 [name]。
FinishedLabel=安装程序已在您的计算机上安装了 [name]。您可以选择已创建的快捷方式来启动该程序。
RunEntryShellExec=运行 %1
ConfirmUninstall=您确定要完全卸载 %1 及其所有组件吗？%n%n注意：您下载的小说文件与个人配置不会被自动删除。
UninstalledAll=%1 已成功从您的计算机上移除。

[CustomMessages]
LaunchProgram=启动拾卷 (Shijuan)
CreateDesktopIcon=创建桌面快捷方式(&D)
KeepUserDataNote=卸载仅移除程序文件，您在“文档\拾卷”中的小说与个人配置将完整保留。
