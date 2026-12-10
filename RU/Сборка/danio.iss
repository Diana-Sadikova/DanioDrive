; SPDX-FileCopyrightText: 2026 Diana G. Sadikova
; SPDX-License-Identifier: GPL-3.0-or-later
; build.py supplies absolute paths for the staged runtime, project and output.
[Setup]
AppId={{2392B6CF-589C-4749-B80C-B469C136ED73}
AppName=DanioDrive (RU)
AppVersion={#ProductVersion}
AppVerName=DanioDrive {#ProductVersion} (RU)
VersionInfoVersion={#ProductVersion}.0
DefaultDirName={localappdata}\Programs\DanioFish-{#ProductVersion}
DefaultGroupName=DanioDrive {#ProductVersion} (RU)
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
DisableWelcomePage=no
WizardStyle=modern
OutputDir={#Stage}
OutputBaseFilename=DanioDrive-{#ProductVersion}-RU-Setup
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\DanioDrive.exe

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; Flags: unchecked

[Dirs]
Name: "{userdocs}\Движение данио — рыбы\Видео"; Flags: uninsneveruninstall
Name: "{userdocs}\Движение данио — рыбы\Результаты"; Flags: uninsneveruninstall

[Files]
Source: "{#AppSource}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppSource}\COPYRIGHT.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\Runtime\*"; DestDir: "{app}\Runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\DanioDrive.exe"; DestDir: "{app}"; Flags: ignoreversion

Source: "{#Stage}\Компоненты\*"; DestDir: "{app}\Компоненты"; Flags: ignoreversion
Source: "{#AppSource}\Руководство.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppSource}\Пример\Квадрат — тёмная модель.avi"; DestDir: "{app}\Пример"; Flags: ignoreversion

[Icons]
Name: "{group}\Руководство"; Filename: "{app}\Руководство.txt"
Name: "{group}\Папка с примером"; Filename: "{app}\Пример"
Name: "{group}\DanioDrive (RU)"; Filename: "{app}\DanioDrive.exe"
Name: "{group}\Видео и результаты"; Filename: "{userdocs}\Движение данио — рыбы"
Name: "{userdesktop}\DanioDrive {#ProductVersion} (RU)"; Filename: "{app}\DanioDrive.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\DanioDrive.exe"; Description: "Запустить программу «DanioDrive»"; Flags: postinstall nowait skipifsilent
