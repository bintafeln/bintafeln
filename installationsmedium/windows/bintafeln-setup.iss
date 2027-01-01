; bintafeln-setup.exe: bintafeln unter Windows per Doppelklick (ADR 0296).
;
; Lädt VirtualBox und das VM-Abbild, richtet beides ein und legt ein Symbol auf den Desktop.
; Bauen (macht .github/workflows/installationsmedium.yml):
;   ISCC /DOvaSumme=<SHA256 von bintafeln-vm.ova> bintafeln-setup.iss
; Neue VirtualBox-Version: VBoxVersion, VBoxDatei und VBoxSumme anpassen
; (https://download.virtualbox.org/virtualbox/<Version>/SHA256SUMS).

#ifndef OvaSumme
  #error OvaSumme fehlt: ISCC /DOvaSumme=... bintafeln-setup.iss
#endif
#define VBoxVersion "7.2.24"
#define VBoxDatei "VirtualBox-7.2.24-175303-Win.exe"
#define VBoxSumme "689ce8e01977ebbc083ff2b7ba330f827d96e4a2d571738ef7882edf2a454bb5"
#define Quelle "https://github.com/bintafeln/bintafeln/releases/download/installationsmedium"

[Setup]
AppId=bintafeln-windows
AppName=bintafeln
AppVersion=1.0
AppPublisher=bintafeln
AppPublisherURL=https://github.com/bintafeln/bintafeln
DefaultDirName={autopf}\bintafeln
DisableDirPage=yes
DisableProgramGroupPage=yes
OutputBaseFilename=bintafeln-setup
OutputDir=.
SetupIconFile=bintafeln.ico
UninstallDisplayIcon={app}\bintafeln.ico
WizardStyle=modern
; Administrator für VirtualBox; die VM selbst gehört dem angemeldeten Benutzer
PrivilegesRequired=admin
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
ExtraDiskSpaceRequired=21474836480

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Messages]
de.WelcomeLabel2=Dieses Programm richtet bintafeln auf Ihrem PC ein.%n%nAn Ihren Dateien und an Windows wird nichts gelöscht. bintafeln läuft in einem eigenen, abgetrennten Bereich (VirtualBox).%n%nSie brauchen eine Internetverbindung. Es werden etwa 1 bis 2 GB heruntergeladen. Rechnen Sie insgesamt mit einer Stunde.
de.FinishedLabel=Es geht jetzt im schwarzen Fenster „bintafeln“ weiter:%n%n1. Passwort ausdenken und zweimal eingeben (beim Tippen sieht man nichts).%n2. Bei der Frage nach der Domain einfach Enter drücken.%n3. 10 bis 30 Minuten warten, bis dort eine Adresse steht.%n%nIst die Maus in dem Fenster gefangen: linke Strg- und linke Alt-Taste zusammen drücken (steht unten rechts am Fenster etwas anderes: diese Taste). Das Fenster danach einfach minimieren.%n%nDanach öffnen Sie bintafeln mit dem neuen Symbol auf dem Desktop. Der PC muss dafür eingeschaltet sein und darf nicht in den Energiesparmodus gehen.

[Files]
Source: "vm-einrichten.ps1"; DestDir: "{app}"
Source: "bintafeln.ico"; DestDir: "{app}"

[UninstallDelete]
Type: files; Name: "{userstartup}\bintafeln.lnk"
Type: files; Name: "{userdesktop}\bintafeln.url"

[Code]
var
  Laden: TDownloadWizardPage;

function VBoxVorhanden: Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf64}\Oracle\VirtualBox\VBoxManage.exe'));
end;

function LaufzeitVorhanden: Boolean;
var
  Wert: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64',
    'Installed', Wert) and (Wert = 1);
end;

function InitializeSetup: Boolean;
var
  Wmi, Dienst, Liste, Pc, Prozessor: Variant;
  Speicher: String;
  Hypervisor, Virtualisierung: Boolean;
begin
  Result := True;
  try
    { Jeden Schritt einzeln: Aufrufe direkt am Ergebnis eines anderen kennt Inno Setup nicht }
    Wmi := CreateOleObject('WbemScripting.SWbemLocator');
    Dienst := Wmi.ConnectServer('.', 'root\CIMV2');
    Liste := Dienst.ExecQuery('SELECT * FROM Win32_ComputerSystem');
    Pc := Liste.ItemIndex(0);
    Liste := Dienst.ExecQuery('SELECT * FROM Win32_Processor');
    Prozessor := Liste.ItemIndex(0);
    Speicher := Pc.TotalPhysicalMemory;
    Hypervisor := Pc.HypervisorPresent;
    Virtualisierung := Prozessor.VirtualizationFirmwareEnabled;
    if (Speicher <> '') and (StrToInt64Def(Speicher, 0) div 1048576 < 6700) then
      Result := SuppressibleMsgBox('Dieser PC hat weniger als 8 GB Arbeitsspeicher. bintafeln läuft dann '
        + 'wahrscheinlich sehr langsam oder gar nicht.' + #13#10#13#10 + 'Trotzdem weitermachen?',
        mbConfirmation, MB_YESNO, IDYES) = IDYES;
    if Result and (not Hypervisor) and (not Virtualisierung) then
      Result := SuppressibleMsgBox('Auf diesem PC ist die Virtualisierung ausgeschaltet. Ohne sie startet '
        + 'bintafeln nicht. Eingeschaltet wird sie im BIOS des PCs (Intel VT-x oder AMD-V/SVM) – '
        + 'am besten von jemandem, der sich damit auskennt.' + #13#10#13#10 + 'Trotzdem weitermachen?',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDYES) = IDYES;
  except
    { Ohne Auskunft von Windows einfach weitermachen }
    Log('Prüfung des PCs nicht möglich: ' + GetExceptionMessage);
  end;
end;

procedure InitializeWizard;
begin
  Laden := CreateDownloadPage('Herunterladen', 'Das kann je nach Internetverbindung etwas dauern.', nil);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  Laden.Clear;
  if not LaufzeitVorhanden then
    Laden.Add('https://aka.ms/vs/17/release/vc_redist.x64.exe', 'vc_redist.x64.exe', '');
  if not VBoxVorhanden then
    Laden.Add('https://download.virtualbox.org/virtualbox/{#VBoxVersion}/{#VBoxDatei}',
      'virtualbox.exe', '{#VBoxSumme}');
  Laden.Add('{#Quelle}/bintafeln-vm.ova', 'bintafeln-vm.ova', '{#OvaSumme}');
  Laden.Show;
  try
    try
      Laden.Download;
    except
      Result := 'Das Herunterladen hat nicht geklappt. Bitte die Internetverbindung prüfen und die '
        + 'neueste bintafeln-setup.exe noch einmal herunterladen und starten.' + #13#10#13#10
        + GetExceptionMessage;
    end;
  finally
    Laden.Hide;
  end;
  if Result <> '' then
    exit;

  if not LaufzeitVorhanden then
    Exec(ExpandConstant('{tmp}\vc_redist.x64.exe'), '/install /quiet /norestart', '', SW_HIDE,
      ewWaitUntilTerminated, Code);
  if not VBoxVorhanden then begin
    Exec(ExpandConstant('{tmp}\virtualbox.exe'), '--silent --ignore-reboot', '', SW_HIDE,
      ewWaitUntilTerminated, Code);
    if not VBoxVorhanden then
      Result := 'VirtualBox ließ sich nicht installieren (Code ' + IntToStr(Code) + '). Bitte den PC neu '
        + 'starten und bintafeln-setup.exe noch einmal ausführen.';
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Abbild: String;
  Code: Integer;
begin
  if CurStep <> ssPostInstall then
    exit;
  WizardForm.StatusLabel.Caption := 'bintafeln wird eingerichtet ...';
  { Aus dem geschützten Ordner des Installers dorthin, wo der Benutzer lesen darf }
  Abbild := ExpandConstant('{app}\bintafeln-vm.ova');
  Code := -1;
  if FileCopy(ExpandConstant('{tmp}\bintafeln-vm.ova'), Abbild, False) then
    if not ExecAsOriginalUser(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\vm-einrichten.ps1') + '"',
      '', SW_HIDE, ewWaitUntilTerminated, Code) then
      Code := -1;
  DeleteFile(Abbild);
  if Code <> 0 then
    SuppressibleMsgBox('bintafeln ließ sich nicht vollständig einrichten (Code ' + IntToStr(Code) + ').' + #13#10#13#10
      + 'Bitte den PC neu starten und bintafeln-setup.exe noch einmal ausführen. Was passiert ist, '
      + 'steht in der Datei bintafeln-einrichten.log im Ordner %TEMP%.', mbError, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    SuppressibleMsgBox('Die Daten von bintafeln sind noch da: Sie liegen in VirtualBox in der Maschine '
      + '„bintafeln“. Erst wenn Sie diese dort löschen, sind auch die Daten weg.', mbInformation, MB_OK, IDOK);
end;
