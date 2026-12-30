& {
$ErrorActionPreference='Stop'; $from='__FROM__'
$key='__KEY__'
if(!([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators')){throw 'Open PowerShell with "Run as administrator" first.'}
if(!(Get-Service sshd -ErrorAction SilentlyContinue)){
Write-Host 'Downloading and installing OpenSSH from Microsoft'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; $m="$env:TEMP\openssh.msi"
Invoke-WebRequest -UseBasicParsing -OutFile $m 'https://github.com/PowerShell/Win32-OpenSSH/releases/download/10.4.0.0p1-Preview/OpenSSH-Win64-v10.4.0.0.msi'
if((Get-FileHash $m).Hash -ne '788D8643464A01EB63640A2FD746F9ED23D106B5A901A35F88DC8CD40E446AC9'){throw 'Download does not match the expected file, stopped.'}
$r=(Start-Process msiexec -Wait -PassThru -ArgumentList "/i `"$m`" /qn /norestart ADDLOCAL=Server").ExitCode; if($r -notin 0,3010){throw "Installer failed with code $r"}}
$open=@(Get-NetFirewallPortFilter | Where-Object LocalPort -eq 22 | Get-NetFirewallRule)+@(Get-NetFirewallApplicationFilter | Where-Object Program -like '*sshd.exe' | Get-NetFirewallRule)
$open | Where-Object {$_.Direction -eq 'Inbound' -and $_.Name -ne 'fan-edit-ssh'} | Disable-NetFirewallRule
if(!(Get-NetFirewallRule -Name 'fan-edit-ssh' -ErrorAction SilentlyContinue)){New-NetFirewallRule -Name 'fan-edit-ssh' -DisplayName 'fan-edit: SSH from main PC only' -Direction Inbound -Protocol TCP -LocalPort 22 -RemoteAddress $from -Action Allow | Out-Null}
Start-Service sshd; Set-Service sshd -StartupType Automatic
$d="$env:ProgramData\ssh"; $a="$d\administrators_authorized_keys"; $c="$d\sshd_config"
foreach($n in 1..15){if((Test-Path $c) -and (Test-Path "$d\ssh_host_ed25519_key.pub")){break}; Start-Sleep 1}
if(!(Test-Path $a) -or !(Select-String -Path $a -SimpleMatch $key -Quiet)){Add-Content -Path $a -Value $key -Encoding ascii}
icacls $a /inheritance:r /grant '*S-1-5-32-544:F' '*S-1-5-18:F' | Out-Null
$t=@(Get-Content $c); if($t[0] -ne 'PasswordAuthentication no'){Set-Content -Path $c -Value (@('PasswordAuthentication no')+$t) -Encoding ascii}
Restart-Service sshd
Write-Host '--- copy everything below back to the chat ---'
"PC: $env:COMPUTERNAME  login: $(whoami)"
Get-CimInstance Win32_VideoController | ForEach-Object {"GPU: $($_.Name)  driver $($_.DriverVersion)"}
if(Get-Command nvidia-smi -ErrorAction SilentlyContinue){nvidia-smi --query-gpu=name,memory.total --format=csv,noheader}
"RAM GB: $([math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB))"
Get-PSDrive -PSProvider FileSystem | Where-Object Free | ForEach-Object {"Disk $($_.Name): $([math]::Round($_.Free/1GB)) GB free"}
Get-Content "$d\ssh_host_ed25519_key.pub"
}
