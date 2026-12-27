#ifndef AppVersion
  #error AppVersion is required
#endif
#ifndef SourceDir
  #error SourceDir is required
#endif
#ifndef OutputPath
  #error OutputPath is required
#endif
#define AppGuid "{D4B7A8C1-6E2F-49A3-B8D5-3C1E9F4A2077}"
#define UninstallKey "Software\Microsoft\Windows\CurrentVersion\Uninstall\" + AppGuid + "_is1"

[Setup]
AppId={{D4B7A8C1-6E2F-49A3-B8D5-3C1E9F4A2077}
AppName=KanaRoll
AppVersion={#AppVersion}
AppVerName=KanaRoll {#AppVersion}
AppPublisher=KanaRoll
AppPublisherURL=https://github.com/met-tk/KanaRoll
AppSupportURL=https://github.com/met-tk/KanaRoll/releases
VersionInfoVersion={#AppVersion}.0
VersionInfoDescription=KanaRoll 安装程序
VersionInfoProductName=KanaRoll
DefaultDirName={localappdata}\Programs\KanaRoll
DefaultGroupName=KanaRoll
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=yes
DisableReadyPage=no
AllowNoIcons=no
UsePreviousAppDir=no
UsePreviousTasks=yes
UninstallDisplayName=KanaRoll
UninstallDisplayIcon={app}\KanaRoll.exe
UninstallLogMode=append
UninstallLogging=no
SetupLogging=no
CloseApplications=yes
RestartApplications=no
SetupMutex=KanaRollSetup
WizardStyle=modern dark
WizardSizePercent=115
SetupIconFile=icon.ico
WizardSmallImageFile=icon.png
InfoBeforeFile=information.txt
OutputDir={#OutputPath}
OutputBaseFilename=KanaRoll-{#AppVersion}-setup-win-x64
Compression=lzma2/normal
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMADictionarySize=32768
LZMANumFastBytes=64

[Languages]
Name: "zhcn"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Messages]
ConfirmUninstall=确定要卸载 KanaRoll 吗？%n%n这将彻底删除 KanaRoll 程序文件、快捷方式、界面主题偏好、WebView2 缓存以及临时试听文件。%n您自己保存的 MIDI、Vocaloid、CeVIO AI、Synthesizer V、KanaRoll 工程及外部声库不会被删除。%n%n如需保留设置，请先退出 KanaRoll 并备份 %%LOCALAPPDATA%%\KanaRoll。
FinishedHeadingLabel=KanaRoll 已准备就绪
FinishedLabel=KanaRoll 已安装到你的电脑。现在可以启动程序并导入旋律或工程开始填词。

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式："; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "data,.updates,installed.json,apply-update.ps1"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "installed.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "information.txt"; DestDir: "{app}"; DestName: "使用与卸载说明.txt"; Flags: ignoreversion
Source: "..\.tools\innosetup\app\License.txt"; DestDir: "{app}\licenses"; DestName: "Inno-Setup.txt"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\KanaRoll"; Filename: "{app}\KanaRoll.exe"; AppUserModelID: "io.github.met-tk.KanaRoll"
Name: "{autodesktop}\KanaRoll"; Filename: "{app}\KanaRoll.exe"; Tasks: desktopicon; AppUserModelID: "io.github.met-tk.KanaRoll"

[Run]
Filename: "{app}\KanaRoll.exe"; Description: "启动 KanaRoll"; Flags: nowait postinstall skipifsilent
Filename: "{app}\KanaRoll.exe"; Flags: nowait postinstall; Check: ShouldAutoRelaunch

[Code]
const
  OwnedId = 'io.github.met-tk.KanaRoll';
  InvalidHandle = $FFFFFFFF;
var
  UninstallLock: THandle;

function CreateFileW(Name: String; Access, Share: LongWord; Security: NativeInt;
  Creation, Flags: LongWord; Template: THandle): THandle;
  external 'CreateFileW@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';
function GetFileAttributesW(Name: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function PlainAncestors(P: String): Boolean;
var Parent: String; Attributes: LongWord;
begin
  Result := False;
  while Length(P) > 3 do begin
    Attributes := GetFileAttributesW(P);
    if (Attributes <> $FFFFFFFF) and ((Attributes and $400) <> 0) then Exit;
    Parent := ExtractFileDir(P);
    if CompareText(Parent, P) = 0 then Break;
    P := Parent;
  end;
  Result := True;
end;

function DataPath: String;
begin
  Result := ExpandConstant('{localappdata}\KanaRoll');
end;

function HasParamFlag(Flag: String): Boolean;
var I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do begin
    if CompareText(ParamStr(I), Flag) = 0 then begin
      Result := True;
      Exit;
    end;
  end;
end;

function NoCloseAppsRequested: Boolean;
begin
  Result := HasParamFlag('/NOCLOSEAPPLICATIONS');
end;

function ShouldAutoRelaunch: Boolean;
begin
  Result := WizardSilent and HasParamFlag('/AUTORELAUNCH');
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo,
  MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := 'KanaRoll {#AppVersion}' + NewLine + NewLine +
    '程序位置：' + NewLine + Space + ExpandConstant('{app}') + NewLine + NewLine +
    '应用数据：' + NewLine + Space + DataPath + NewLine + NewLine +
    '仅为当前 Windows 用户安装，并添加开始菜单快捷方式。' + NewLine +
    '覆盖升级将保留主题配色、编辑器偏好与本地状态。' + NewLine +
    '卸载将彻底清理程序、快捷方式、注册表、WebView2 缓存及临时试听文件，不会触碰个人工程。';
  if MemoTasksInfo <> '' then Result := Result + NewLine + NewLine + MemoTasksInfo;
end;

function ValidData: Boolean;
var Owner: AnsiString;
begin
  Result := PlainAncestors(DataPath) and PlainAncestors(DataPath + '\.kanaroll-owned');
  if not Result then Exit;
  if not DirExists(DataPath) then Exit;
  Result := LoadStringFromFile(DataPath + '\.kanaroll-owned', Owner) and (Trim(String(Owner)) = OwnedId);
end;

function InstalledMarker: Boolean;
var Marker: AnsiString;
begin
  Result := PlainAncestors(ExpandConstant('{app}\installed.json')) and
    LoadStringFromFile(ExpandConstant('{app}\installed.json'), Marker) and
    (Trim(String(Marker)) = '{"appId":"io.github.met-tk.KanaRoll","installed":true}');
end;

function HasEntries(Directory: String): Boolean;
var Find: TFindRec;
begin
  Result := False;
  if FindFirst(Directory + '\*', Find) then begin
    try
      repeat
        if (Find.Name <> '.') and (Find.Name <> '..') then begin Result := True; Break; end;
      until not FindNext(Find);
    finally FindClose(Find); end;
  end;
end;

function NotDowngrade: Boolean;
var OldVersion: String; OldNumber, NewNumber: Int64;
begin
  Result := True;
  if RegQueryStringValue(HKCU, '{#UninstallKey}', 'DisplayVersion', OldVersion) then begin
    if not StrToVersion(OldVersion, OldNumber) then begin Result := False; Exit; end;
    if not StrToVersion('{#AppVersion}', NewNumber) then begin Result := False; Exit; end;
    Result := ComparePackedVersion(OldNumber, NewNumber) <= 0;
  end;
end;

function ExeUnlocked(TargetExe: String): Boolean;
var Handle: THandle;
begin
  if not FileExists(TargetExe) then begin
    Result := True;
    Exit;
  end;
  Handle := CreateFileW(TargetExe, $C0000000, 0, 0, 3, 0, 0);
  if Handle <> InvalidHandle then begin
    CloseHandle(Handle);
    Result := True;
  end else
    Result := False;
end;

function AppClosed: Boolean;
var Locator, Service, Processes, Item: Variant; I: Integer; TargetExe: String;
begin
  Result := False;
  TargetExe := ExpandConstant('{app}\KanaRoll.exe');
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('', 'root\CIMV2');
    Processes := Service.ExecQuery('SELECT ExecutablePath FROM Win32_Process WHERE Name = ''KanaRoll.exe''');
    for I := 0 to Processes.Count - 1 do begin
      Item := Processes.ItemIndex(I);
      if VarIsNull(Item.ExecutablePath) or VarIsEmpty(Item.ExecutablePath) then Exit;
      if CompareText(String(Item.ExecutablePath), TargetExe) = 0 then Exit;
    end;
    Result := True;
  except
    Log('Cannot verify running KanaRoll processes: ' + GetExceptionMessage);
    Result := ExeUnlocked(TargetExe);
  end;
end;

function GracefulCloseMainWindow(TargetExe: String): Boolean;
var
  Locator, Service, Processes, Item: Variant;
  I, Code, Pid: Integer;
  TaskKillExe: String;
begin
  Result := False;
  TaskKillExe := ExpandConstant('{sys}\taskkill.exe');
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('', 'root\CIMV2');
    Processes := Service.ExecQuery('SELECT ProcessId, ExecutablePath FROM Win32_Process WHERE Name = ''KanaRoll.exe''');
    for I := 0 to Processes.Count - 1 do begin
      Item := Processes.ItemIndex(I);
      if VarIsNull(Item.ExecutablePath) or VarIsEmpty(Item.ExecutablePath) then Continue;
      if CompareText(String(Item.ExecutablePath), TargetExe) <> 0 then Continue;
      Pid := Integer(Item.ProcessId);
      if Pid > 0 then begin
        Exec(TaskKillExe, '/PID ' + IntToStr(Pid), '', SW_HIDE, ewWaitUntilTerminated, Code);
        Result := True;
      end;
    end;
  except
    Log('GracefulCloseMainWindow failed: ' + GetExceptionMessage);
  end;
end;

procedure TerminateMatchingProcesses(TargetExe: String);
var
  Locator, Service, Processes, Item: Variant;
  I, Code, Pid: Integer;
  TaskKillExe: String;
begin
  TaskKillExe := ExpandConstant('{sys}\taskkill.exe');
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('', 'root\CIMV2');
    Processes := Service.ExecQuery('SELECT ProcessId, ExecutablePath FROM Win32_Process WHERE Name = ''KanaRoll.exe''');
    for I := 0 to Processes.Count - 1 do begin
      Item := Processes.ItemIndex(I);
      if VarIsNull(Item.ExecutablePath) or VarIsEmpty(Item.ExecutablePath) then Continue;
      if CompareText(String(Item.ExecutablePath), TargetExe) <> 0 then Continue;
      Pid := Integer(Item.ProcessId);
      if Pid > 0 then begin
        if not Exec(TaskKillExe, '/F /T /PID ' + IntToStr(Pid), '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then begin
          try
            Item.Terminate(0);
          except
            Log('WMI Terminate skipped for PID ' + IntToStr(Pid));
          end;
        end;
      end;
    end;
  except
    Log('TerminateMatchingProcesses failed: ' + GetExceptionMessage);
  end;
end;

function StopInstalledApp: Boolean;
var TargetExe: String; I: Integer;
begin
  TargetExe := ExpandConstant('{app}\KanaRoll.exe');
  if AppClosed and ExeUnlocked(TargetExe) then begin
    Result := True;
    Exit;
  end;

  if GracefulCloseMainWindow(TargetExe) then begin
    for I := 1 to 12 do begin
      Sleep(200);
      if AppClosed then Break;
    end;
  end;

  TerminateMatchingProcesses(TargetExe);

  for I := 1 to 30 do begin
    if AppClosed and ExeUnlocked(TargetExe) then begin
      Sleep(120);
      Result := True;
      Exit;
    end;
    if I = 10 then TerminateMatchingProcesses(TargetExe);
    Sleep(200);
  end;

  Result := AppClosed and ExeUnlocked(TargetExe);
end;

function InitializeSetup: Boolean;
begin
  Result := NotDowngrade;
  if not Result then
    SuppressibleMsgBox('已安装的版本更新，或其版本信息无效。为保护本地配置，不能降级覆盖安装较旧版本。', mbError, MB_OK, IDOK);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if CompareText(RemoveBackslashUnlessRoot(ExpandConstant('{app}')), ExpandConstant('{localappdata}\Programs\KanaRoll')) <> 0 then begin
    Result := '安装版使用固定的当前用户目录。请移除自定义 /DIR 参数后重试。';
    Exit;
  end;
  if not PlainAncestors(ExpandConstant('{app}')) then begin
    Result := '安装路径经过目录联接，已停止安装。';
    Exit;
  end;
  if HasEntries(ExpandConstant('{app}')) and not InstalledMarker then begin
    Result := '安装目录已被其他文件占用。请先备份或移走该目录。';
    Exit;
  end;
  if DirExists(DataPath) and not ValidData then begin
    Result := '数据目录缺少有效归属标记或经过目录联接。请先备份该目录，再重试。';
    Exit;
  end;
  if not NotDowngrade then begin
    Result := '已安装的版本更新，不能降级覆盖。';
    Exit;
  end;

  if not NoCloseAppsRequested then StopInstalledApp;

  if (not AppClosed) or (not ExeUnlocked(ExpandConstant('{app}\KanaRoll.exe'))) then begin
    Result := '无法自动关闭正在运行的 KanaRoll 进程，或程序文件被其他软件占用。请手动退出 KanaRoll 后重试。';
    Exit;
  end;
end;

function InitializeUninstall: Boolean;
begin
  UninstallLock := InvalidHandle;
  Result := (CompareText(RemoveBackslashUnlessRoot(ExpandConstant('{app}')), ExpandConstant('{localappdata}\Programs\KanaRoll')) = 0)
    and PlainAncestors(ExpandConstant('{app}')) and InstalledMarker and ValidData;
  if not Result then begin
    SuppressibleMsgBox('路径或数据归属校验未通过。为避免误删，卸载已停止。请先检查安装与数据目录。', mbError, MB_OK, IDOK);
    Exit;
  end;
  if NoCloseAppsRequested then begin
    if (not AppClosed) or (not ExeUnlocked(ExpandConstant('{app}\KanaRoll.exe'))) then begin
      Result := False;
      SuppressibleMsgBox('KanaRoll 仍在运行或文件被占用，请先退出程序后重新卸载。', mbError, MB_OK, IDOK);
      Exit;
    end;
  end;
end;

procedure CleanTempPreviewDir;
var TempRoot, PreviewDir: String;
begin
  TempRoot := Trim(GetEnv('TEMP'));
  if TempRoot = '' then TempRoot := Trim(GetEnv('TMP'));
  if (Length(TempRoot) < 3) or (TempRoot[2] <> ':') or (TempRoot[3] <> '\') then Exit;
  PreviewDir := AddBackslash(TempRoot) + 'kanaroll_preview';
  if DirExists(PreviewDir) and PlainAncestors(PreviewDir) then begin
    DelTree(PreviewDir, True, True, True);
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var ResidualUpdates: String;
begin
  if Step = usUninstall then begin
    if not NoCloseAppsRequested then begin
      if not StopInstalledApp then
        RaiseException('无法自动结束正在运行的 KanaRoll 进程，请手动退出后重新卸载。');
    end;
    if FileExists(ExpandConstant('{app}\KanaRoll.exe')) then begin
      { Share DELETE allows uninstaller to remove exe while preventing a new launch. }
      UninstallLock := CreateFileW(ExpandConstant('{app}\KanaRoll.exe'), $80000000, 4, 0, 3, 0, 0);
      if UninstallLock = InvalidHandle then
        RaiseException('KanaRoll 程序文件仍被占用，请关闭占用程序后重试卸载。');
    end;
    if not ValidData then RaiseException('数据路径校验发生变化，已停止清理。');
    if DirExists(DataPath) and not DelTree(DataPath, True, True, True) then begin
      SaveStringToFile(DataPath + '\.kanaroll-owned', OwnedId, False);
      RaiseException('KanaRoll 应用数据未能全部清理，请关闭占用后重试卸载。');
    end;
    CleanTempPreviewDir;
  end;

  if Step = usPostUninstall then begin
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', OwnedId);
    if UninstallLock <> InvalidHandle then begin
      CloseHandle(UninstallLock);
      UninstallLock := InvalidHandle;
    end;
    ResidualUpdates := ExpandConstant('{app}\.updates');
    if DirExists(ResidualUpdates) and PlainAncestors(ResidualUpdates) then
      DelTree(ResidualUpdates, True, True, True);
    if DirExists(ExpandConstant('{app}')) and PlainAncestors(ExpandConstant('{app}')) then
      RemoveDir(ExpandConstant('{app}'));
  end;
end;

procedure DeinitializeUninstall;
begin
  if UninstallLock <> InvalidHandle then CloseHandle(UninstallLock);
end;
