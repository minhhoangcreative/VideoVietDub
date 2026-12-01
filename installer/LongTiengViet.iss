; VideoVietDub per-user installer. Compiled by Xay-Dung-Setup.ps1 with:
;   ISCC.exe /DAppVersion=... /DAppVersionNumeric=... /DBuildRoot=... /DOutputDir=... VideoVietDub.iss
; Save as UTF-8 with BOM so Vietnamese text survives the compiler's ANSI fallback.
#ifndef AppVersion
  #define AppVersion "0"
#endif
#ifndef AppVersionNumeric
  #define AppVersionNumeric "0.0.0.0"
#endif
#ifndef BuildRoot
  #define BuildRoot "..\build"
#endif
#ifndef OutputDir
  #define OutputDir ".."
#endif

[Setup]
AppId={{8E0C5B7A-2F4D-4E9B-B3C1-6A7D8F9E0F12}
AppName=VideoVietDub
AppVerName=VideoVietDub {#AppVersion}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersionNumeric}
AppPublisher=VideoVietDub
AppComments=Lồng tiếng Việt cho video YouTube và video trên máy
DefaultDirName={localappdata}\Programs\VideoVietDub
DefaultGroupName=VideoVietDub
DisableProgramGroupPage=yes
; Installs into the user profile: no UAC, no admin rights.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=VideoVietDub-Setup
SetupIconFile={#BuildRoot}\app\VideoVietDub.ico
UninstallDisplayIcon={app}\VideoVietDub.ico
UninstallDisplayName=VideoVietDub
; Around 500 MB of binaries (Python, PySide6, Node, wheels): solid LZMA2 keeps the download small.
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMADictionarySize=65536
WizardStyle=modern
ShowLanguageDialog=no
CloseApplications=yes
RestartIfNeededByRun=no

[Languages]
Name: "vi"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupAppTitle=Cài đặt VideoVietDub
SetupWindowTitle=Thiết lập VideoVietDub
WelcomeLabel1=Chào mừng đến với trình cài đặt VideoVietDub
WelcomeLabel2=Trình này sẽ cài VideoVietDub (Lồng tiếng Việt) lên máy bạn.%n%nKhông cần quyền quản trị và không cần Internet. Giọng VieNeu và các mô hình AI sẽ được tải khi bạn dùng tới lần đầu.%n%nKhuyến nghị đóng mọi cửa sổ VideoVietDub khác trước khi tiếp tục.
WizardWelcome=Chào mừng
WizardSelectDir=Chọn thư mục cài
WizardSelectTasks=Tác vụ thêm
WizardInstalling=Đang cài
WizardFinished=Hoàn tất
SelectDirDesc=Chọn thư mục nhận VideoVietDub.
SelectDirLabel3=Trình cài sẽ đặt VideoVietDub vào thư mục sau.
InstallingLabel=Đang giải nén VideoVietDub vào máy, vui lòng đợi.
FinishedHeadingLabel=Hoàn tất trình cài đặt VideoVietDub
FinishedLabel=VideoVietDub đã sẵn sàng. Dữ liệu dự án và mô hình nằm riêng trong thư mục người dùng, không bị xoá khi gỡ cài đặt.
ButtonBack=< &Quay lại
ButtonNext=&Tiếp >
ButtonInstall=&Cài
ButtonFinish=&Hoàn tất
ExitSetupMessage=Thiết lập chưa hoàn tất. Nếu thoát bây giờ, ứng dụng sẽ chưa chạy được.%n%nBạn có thể chạy lại VideoVietDub-Setup.exe bất cứ lúc nào.%n%nThoát thiết lập?

[CustomMessages]
DesktopIcon=Tạo lối tắt trên &Desktop
SettingUp=Đang tạo môi trường Python và cài thư viện (2 đến 5 phút, không cần Internet)…
SetupFailed=Môi trường Python chưa cài được. Ứng dụng có thể không chạy.%n%nNhật ký:%n%1%n%nHãy chạy lại VideoVietDub-Setup.exe, hoặc gửi tệp nhật ký trên cho người hỗ trợ.
LaunchApp=Khởi chạy VideoVietDub

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Application files staged from git (src\videovietdub package, setup_offline.py, ZIP launcher, icon, vc-runtime).
Source: "{#BuildRoot}\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Python 3.12.16 standalone and Node.js 24.22.3 (only node.exe) come from the same pinned archives as the ZIP installer.
Source: "{#BuildRoot}\python\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#BuildRoot}\node.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#BuildRoot}\node-LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
; Wheels for requirements-win-x64.txt; deleted again once setup_offline.py has installed them.
Source: "{#BuildRoot}\wheels\*"; DestDir: "{app}\wheels"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; pythonw launches the Qt GUI without a console window; -X utf8 replaces the PYTHONUTF8 the ZIP launcher sets,
; -B keeps __pycache__ out of src\. The package is found through the .pth file setup_offline.py writes.
Name: "{group}\VideoVietDub"; Filename: "{code:GetDataDir}\venv\Scripts\pythonw.exe"; Parameters: "-X utf8 -B -m videovietdub"; WorkingDir: "{app}"; IconFilename: "{app}\VideoVietDub.ico"
Name: "{autodesktop}\VideoVietDub"; Filename: "{code:GetDataDir}\venv\Scripts\pythonw.exe"; Parameters: "-X utf8 -B -m videovietdub"; WorkingDir: "{app}"; IconFilename: "{app}\VideoVietDub.ico"; Tasks: desktopicon

[Run]
Filename: "{code:GetDataDir}\venv\Scripts\pythonw.exe"; Parameters: "-X utf8 -B -m videovietdub"; WorkingDir: "{app}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent; Check: EnvironmentReady

[UninstallDelete]
; Only reached if setup failed before the wheels were removed.
Type: filesandordirs; Name: "{app}\wheels"
Type: files; Name: "{app}\.data-folder"

[Code]
var
  DataDir: String;
  EnvironmentExitCode: Integer;

function GetDataDir(Param: String): String;
begin
  Result := DataDir;
end;

procedure InitializeWizard();
var
  DefaultDir, LegacyDir: String;
begin
  DataDir := ExpandConstant('{param:DATA|}');
  if DataDir <> '' then
    Exit;
  DefaultDir := ExpandConstant('{localappdata}\LongTiengViet');
  LegacyDir := ExpandConstant('{localappdata}\LongTiengViet-Windows\data');
  if (not DirExists(DefaultDir)) and DirExists(LegacyDir) then
    DataDir := LegacyDir
  else
    DataDir := DefaultDir;
end;

function EnvironmentReady(): Boolean;
begin
  Result := EnvironmentExitCode = 0;
end;

function GetCustomSetupExitCode(): Integer;
begin
  Result := EnvironmentExitCode;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Python, Params: String;
begin
  if CurStep <> ssPostInstall then
    Exit;
  WizardForm.StatusLabel.Caption := CustomMessage('SettingUp');
  Python := ExpandConstant('{app}\python\python.exe');
  Params := '-I -X utf8 "' + ExpandConstant('{app}\setup_offline.py') + '" --app "' + ExpandConstant('{app}') +
            '" --data "' + DataDir + '"';
  Log('setup_offline: ' + Python + ' ' + Params);
  if not Exec(Python, Params, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    ResultCode := -1;
  Log('setup_offline exit code ' + IntToStr(ResultCode));
  if ResultCode = 0 then begin
    DelTree(ExpandConstant('{app}\wheels'), True, True, True);
  end else begin
    EnvironmentExitCode := 10;
    SuppressibleMsgBox(FmtMessage(CustomMessage('SetupFailed'), [DataDir + '\setup-offline.log']), mbError, MB_OK, IDOK);
  end;
end;

// Python may have written bytecode caches into its own standard library and under src\; the installer
// never registered those, so the bundled interpreter folder and the cache folders are removed here.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then begin
    DelTree(ExpandConstant('{app}\python'), True, True, True);
    DelTree(ExpandConstant('{app}\src'), True, True, True);
    DelTree(ExpandConstant('{app}\__pycache__'), True, True, True);
    RemoveDir(ExpandConstant('{app}'));
  end;
end;
