; SPDX-FileCopyrightText: 2026 Diana G. Sadikova
; SPDX-License-Identifier: GPL-3.0-or-later
; build.py supplies absolute paths for the staged runtime, project and output.
[Setup]
AppId={{ADA48F03-ED49-4577-A929-A041711238F6}
AppName=DanioDrive (EN)
AppVersion={#ProductVersion}
AppVerName=DanioDrive {#ProductVersion} (EN)
VersionInfoVersion={#ProductVersion}.0
DefaultDirName={localappdata}\Programs\DanioFish-EN-{#ProductVersion}
DefaultGroupName=DanioDrive {#ProductVersion} (EN)
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
DisableWelcomePage=no
WizardStyle=modern
OutputDir={#Stage}
OutputBaseFilename=DanioDrive-{#ProductVersion}-EN-Setup
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\DanioDrive.exe

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Dirs]
Name: "{userdocs}\Danio Fish Movement\Videos"; Flags: uninsneveruninstall
Name: "{userdocs}\Danio Fish Movement\Results"; Flags: uninsneveruninstall

[Files]
Source: "{#AppSource}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppSource}\COPYRIGHT.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\Runtime\*"; DestDir: "{app}\Runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\DanioDrive.exe"; DestDir: "{app}"; Flags: ignoreversion

Source: "{#Stage}\Components\*"; DestDir: "{app}\Components"; Flags: ignoreversion
Source: "{#AppSource}\User Guide.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppSource}\Examples\Square - dark model.avi"; DestDir: "{app}\Examples"; Flags: ignoreversion

[Icons]
Name: "{group}\User Guide"; Filename: "{app}\User Guide.txt"
Name: "{group}\Examples folder"; Filename: "{app}\Examples"
Name: "{group}\DanioDrive (EN)"; Filename: "{app}\DanioDrive.exe"
Name: "{group}\Videos and results"; Filename: "{userdocs}\Danio Fish Movement"
Name: "{userdesktop}\DanioDrive {#ProductVersion} (EN)"; Filename: "{app}\DanioDrive.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\DanioDrive.exe"; Description: "Start DanioDrive"; Flags: postinstall nowait skipifsilent
