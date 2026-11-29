; GradeLab 安装包（Inno Setup 6）
; 编译：ISCC.exe installer.iss

#define MyAppName "GradeLab"
#define MyAppVersion "1.0.1Beta"
#define MyAppExeName "GradeLab.exe"
#define MyAppPublisher "GradeLab"
#define MyAppURL "https://github.com/antent-co/GradeLab"

[Setup]
AppId={{B0E7C4F2-5D3A-4E8B-9C1F-6A2D7E4F8B10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\GradeLab
DefaultGroupName=GradeLab
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=GradeLab-Setup-{#MyAppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile=installer\wizard-0.bmp
WizardImageStretch=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
ShowLanguageDialog=yes
VersionInfoVersion=1.0.1.0
VersionInfoDescription=GradeLab Setup / GradeLab 安装程序
VersionInfoCompany=GradeLab
VersionInfoProductName=GradeLab

[Languages]
Name: "chinesesimplified"; MessagesFile: "installer\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
chinesesimplified.ReadmeChinese=使用说明（中文）
chinesesimplified.ReadmeEnglish=README (English)
chinesesimplified.ReadmePageTitle=安装说明与免责声明
chinesesimplified.ReadmePageSubtitle=请先阅读以下内容，再继续安装
english.ReadmeChinese=使用说明 (Chinese)
english.ReadmeEnglish=README (English)
english.ReadmePageTitle=Setup Guide and Disclaimer
english.ReadmePageSubtitle=Please read this before continuing

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
Source: "dist\GradeLab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "installer\readme-zh.txt"; DestDir: "{app}"; DestName: "使用说明-中文.txt"; Flags: ignoreversion
Source: "installer\readme-en.txt"; DestDir: "{app}"; DestName: "README-English.txt"; Flags: ignoreversion
Source: "installer\readme-zh.txt"; DestDir: "{tmp}"; Flags: dontcopy
Source: "installer\readme-en.txt"; DestDir: "{tmp}"; Flags: dontcopy
Source: "installer\wizard-*.bmp"; DestDir: "{tmp}"; Flags: dontcopy

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:ReadmeChinese}"; Filename: "{app}\使用说明-中文.txt"
Name: "{group}\{cm:ReadmeEnglish}"; Filename: "{app}\README-English.txt"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  WizardFrameCount = 8;

var
  WizardFrames: array[0..WizardFrameCount - 1] of String;
  WizardFrameIndex: Integer;
  WizardTimerID: Integer;

function SetTimer(hWnd, nIDEvent, uElapse, lpTimerFunc: Longword): Longword;
external 'SetTimer@user32.dll stdcall';

function KillTimer(hWnd, nIDEvent: Longword): Bool;
external 'KillTimer@user32.dll stdcall';

procedure AnimateWizard(Arg1, Arg2, Arg3, Arg4: Longword);
begin
  if WizardForm = nil then
    Exit;
  WizardFrameIndex := (WizardFrameIndex + 1) mod WizardFrameCount;
  if WizardForm.WizardBitmapImage <> nil then
    WizardForm.WizardBitmapImage.Bitmap.LoadFromFile(WizardFrames[WizardFrameIndex]);
  if WizardForm.WizardBitmapImage2 <> nil then
    WizardForm.WizardBitmapImage2.Bitmap.LoadFromFile(WizardFrames[WizardFrameIndex]);
end;

procedure InitializeWizard;
var
  ReadmeFile: string;
  Lines: TArrayOfString;
  ReadmeText: string;
  I, J: Integer;
begin
  // 动态背景：8 帧渐变光斑，安装向导左侧循环播放
  for J := 0 to WizardFrameCount - 1 do
  begin
    WizardFrames[J] := ExpandConstant('{tmp}\wizard-' + IntToStr(J) + '.bmp');
    ExtractTemporaryFile('wizard-' + IntToStr(J) + '.bmp');
  end;
  if WizardForm <> nil then
  begin
    if WizardForm.WizardBitmapImage <> nil then
    begin
      WizardForm.WizardBitmapImage.Stretch := True;
      WizardForm.WizardBitmapImage.Bitmap.LoadFromFile(WizardFrames[0]);
    end;
    if WizardForm.WizardBitmapImage2 <> nil then
    begin
      WizardForm.WizardBitmapImage2.Stretch := True;
      WizardForm.WizardBitmapImage2.Bitmap.LoadFromFile(WizardFrames[0]);
    end;
    WizardFrameIndex := 0;
    WizardTimerID := SetTimer(0, 0, 220, CreateCallback(@AnimateWizard));
  end;

  if ActiveLanguage = 'chinesesimplified' then
    ReadmeFile := 'readme-zh.txt'
  else
    ReadmeFile := 'readme-en.txt';

  ExtractTemporaryFile(ReadmeFile);
  if LoadStringsFromFile(ExpandConstant('{tmp}\' + ReadmeFile), Lines) then
  begin
    ReadmeText := '';
    for I := 0 to GetArrayLength(Lines) - 1 do
      ReadmeText := ReadmeText + Lines[I] + #13#10;

    CreateOutputMsgPage(
      wpWelcome,
      ExpandConstant('{cm:ReadmePageTitle}'),
      ExpandConstant('{cm:ReadmePageSubtitle}'),
      ReadmeText
    );
  end;
end;

procedure DeinitializeSetup;
begin
  if WizardTimerID <> 0 then
  begin
    KillTimer(0, WizardTimerID);
    WizardTimerID := 0;
  end;
end;
