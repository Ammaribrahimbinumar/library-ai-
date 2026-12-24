#define AppName "LibraryAI"
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#define AppPublisher "LibraryAI"
#define AppExeName "LibraryAI.exe"

[Setup]
AppId={{A2F7A4A1-4D1B-4F7E-9E3C-7A7E1A1B2601}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\LibraryAI
DefaultGroupName={#AppName}
OutputDir=..\..
OutputBaseFilename=LibraryAI-Windows-Setup
SetupIconFile=..\\..\\assets\\libraryai.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExeName}
PrivilegesRequired=admin

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked
Name: "installai"; Description: "Download and install the local AI engine and model now (about 3.2 GB; requires internet and about 8 GB free)"; GroupDescription: "Local AI setup:"; Flags: checkedonce

[Files]
Source: "..\..\dist\LibraryAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\dist\LibraryAI-AI-Setup.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\LibraryAI"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\LibraryAI"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\LibraryAI-AI-Setup.exe"; Description: "Install local AI engine and model"; StatusMsg: "Downloading and installing the local AI engine and model (this may take some time)..."; Flags: waituntilterminated runasoriginaluser; Check: IsTaskSelected("installai")
Filename: "{app}\{#AppExeName}"; Description: "Launch LibraryAI"; Flags: postinstall nowait skipifsilent
