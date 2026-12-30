# Runs on a helper PC. It knows only these actions, works only in its own folder, and stops only programs that run from it
param([Parameter(Mandatory)][ValidateSet('setup','test','start','stop','status','remove')][string]$Action, [string]$Torch='', [switch]$Encoder, [double]$Reserve=1.5, [int]$Port=8199, [switch]$Yes)
$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'
$r=$PSScriptRoot; if($r.Length -lt 4){throw 'refused: the folder must not be a whole drive'}
$comfy="$r\ComfyUI"; $py="$r\venv\Scripts\python.exe"; $info="$r\worker.json"
$env:TEMP="$r\tmp"; $env:TMP=$env:TEMP; $env:UV_CACHE_DIR="$r\uvcache"; $env:UV_PYTHON_INSTALL_DIR="$r\python"; $env:UV_HTTP_TIMEOUT='300'; $env:HF_HUB_OFFLINE='1'; $env:PYTHONUTF8='1'

function Get-Ours { @(Get-CimInstance Win32_Process | ? {$_.ExecutablePath -and $_.ExecutablePath.StartsWith("$r\",[StringComparison]::OrdinalIgnoreCase)}) }
function Stop-Ours { Get-Ours | % {"stop $($_.ProcessId) $($_.Name)"; Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue}; Start-Sleep 2; "left: $((Get-Ours).Count)" }
function Invoke-Step([string]$c) { cmd /c "$c 2>&1" | Select-Object -Last 4; if($LASTEXITCODE){throw "failed with code ${LASTEXITCODE}: $c"} }
function Get-File([string]$url,[string]$to,[string]$sha,[long]$size) {
  # a file under its final name is complete and checked. curl goes on where an earlier try stopped
  if(Test-Path $to){"have $(Split-Path $to -Leaf)"; return}
  New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null
  $p="$to.part"; $n=Split-Path $to -Leaf; $t=Get-Date; $have=$(if(Test-Path $p){(Get-Item $p).Length}else{0})
  if($size -and $have -gt $size){Remove-Item $p; $have=0}
  # without a known size there is nothing to compare a rest with, so the file starts again
  if(-not $size -and $have){Remove-Item $p}
  if(-not $size -or $have -lt $size){
    "getting $n"
    cmd /c "curl.exe --silent --show-error --fail --location --retry 8 --retry-all-errors --speed-limit 1000 --speed-time 60 --continue-at - --output `"$p`" `"$url`" 2>&1"
    if($LASTEXITCODE){throw "the download of $n stopped, run setup again to go on"}
  }
  if($sha -and (Get-FileHash $p).Hash -ne $sha){Remove-Item $p; throw "$n does not match its checksum and was deleted, run setup again"}
  Move-Item $p $to; "  ok, $([int]((Get-Date)-$t).TotalSeconds) s"
}
function Expand-Source([string]$zip,[string]$to) {
  if(Test-Path $to){return}
  $x="$r\tmp\x"; if(Test-Path $x){Remove-Item $x -Recurse -Force}
  Expand-Archive $zip $x; Move-Item (Get-ChildItem $x | Select-Object -First 1).FullName $to; Remove-Item $zip
}
function Get-TorchIndex {
  if($Torch){return $Torch}
  foreach($g in (Get-CimInstance Win32_VideoController).Name){
    if($g -match 'RTX'){return 'https://download.pytorch.org/whl/cu128'}
    if($g -match 'GTX (9|10|16)'){return 'https://download.pytorch.org/whl/cu126'}
    if($g -match 'RX 7\d\d\d'){return 'https://repo.amd.com/rocm/whl/gfx110X-all/'}
    if($g -match 'RX 6\d\d\d'){return 'https://repo.amd.com/rocm/whl/gfx103X-all/'}
  }
  throw "no known PyTorch build for: $((Get-CimInstance Win32_VideoController).Name -join ', '). Set torch in the PC's config entry to the address of a package index"
}

switch($Action) {
'setup' {
  $need=$(if(Test-Path "$comfy\models\unet\vace-Q5_K_M.gguf"){10}else{35})+$(if($Encoder){8}else{0})
  if((Get-PSDrive $r[0]).Free/1GB -lt $need){throw "less than $need GB free on $($r.Substring(0,2))"}
  if((Get-Ours).Count){throw 'the server is running, stop it first'}
  New-Item -ItemType Directory -Force "$r\tmp" | Out-Null
  $index=Get-TorchIndex; "PyTorch from $index"
  # a newer uv (0.14.0) refuses AMD's packages: "Invalid entry point name amdclang++"
  if((Test-Path "$r\uv.exe") -and (& "$r\uv.exe" --version) -notmatch ' 0\.9\.16'){Remove-Item "$r\uv.exe"}
  if(-not (Test-Path "$r\uv.exe")){
    Get-File 'https://github.com/astral-sh/uv/releases/download/0.9.16/uv-x86_64-pc-windows-msvc.zip' "$r\tmp\uv.zip" 'e498a1d5983da7727af96b63ddfcd52ee883173552664ad0b629b3d4c7a46e91'
    Expand-Archive "$r\tmp\uv.zip" "$r\tmp\uv" -Force; Move-Item "$r\tmp\uv\uv.exe" "$r\uv.exe"; Remove-Item "$r\tmp\uv*" -Recurse -Force
  }
  # nothing outside the folder: no entry in the registry and no link in the user's bin folder
  Invoke-Step "`"$r\uv.exe`" python install 3.12 --no-bin --no-registry"
  Invoke-Step "`"$r\uv.exe`" venv --allow-existing --python 3.12 `"$r\venv`""
  Invoke-Step "`"$r\uv.exe`" pip install --python `"$py`" --index $index --default-index https://pypi.org/simple torch==2.11.0 torchvision==0.26.0 torchaudio==2.11.0"
  Invoke-Step "`"$r\uv.exe`" pip install --python `"$py`" --requirement `"$r\requirements.txt`""
  if(-not (Test-Path $comfy)){ Get-File 'https://github.com/comfyanonymous/ComfyUI/archive/908b255d84823bcd8449ce149bdd1ef3706a6490.zip' "$r\tmp\comfy.zip"; Expand-Source "$r\tmp\comfy.zip" $comfy }
  if(-not (Test-Path "$comfy\custom_nodes\ComfyUI-GGUF")){ Get-File 'https://github.com/city96/ComfyUI-GGUF/archive/6ea2651e7df66d7585f6ffee804b20e92fb38b8a.zip' "$r\tmp\gguf.zip"; Expand-Source "$r\tmp\gguf.zip" "$comfy\custom_nodes\ComfyUI-GGUF" }
  Copy-Item "$r\farm_nodes.py" "$comfy\custom_nodes\farm_nodes.py" -Force
  # ComfyUI 0.50.0 uses one full-size slice when the length does not divide evenly, and a 12 GB card then runs out of memory
  $f="$comfy\comfy\ldm\modules\attention.py"; $s=[IO.File]::ReadAllText($f)
  $bad='slice_size = q.shape[1] // steps if (q.shape[1] % steps) == 0 else q.shape[1]'
  if($s.Contains($bad)){[IO.File]::WriteAllText($f,$s.Replace($bad,'slice_size = -(-q.shape[1] // steps)')); 'attention slices fixed'}
  $h='https://huggingface.co'; $m="$comfy\models"
  Get-File "$h/Kijai/WanVideo_comfy/resolve/main/Lightx2v/lightx2v_T2V_14B_cfg_step_distill_v2_lora_rank64_bf16.safetensors" "$m\loras\lightx2v.safetensors" '37d49218544b9e0bfb8e831d1399f451fbc5068aff6474f42a90c928363c3573' 630697104
  if($Encoder){
    Get-File "$h/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors" "$m\vae\wan_2.1_vae.safetensors" '2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b' 253815318
    Get-File "$h/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors" "$m\text_encoders\umt5_xxl_fp8.safetensors" 'c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68' 6735906897
  }
  Get-File "$h/QuantStack/Wan2.1_14B_VACE-GGUF/resolve/main/Wan2.1_14B_VACE-Q5_K_M.gguf" "$m\unet\vace-Q5_K_M.gguf" '40dc6bf86a8b2541607be57b2c8f50f423f104ff0955fda13ae7d52a910d28f0' 13037336480
  Invoke-Step "`"$r\uv.exe`" cache clean"
  cmd /c "`"$py`" `"$r\gpu_test.py`" `"$info`" 2>&1"; if($LASTEXITCODE){throw 'the graphics card failed the test'}
  'SETUP DONE'
}
'test' { cmd /c "`"$py`" `"$r\gpu_test.py`" `"$info`" 2>&1"; exit $LASTEXITCODE }
'status' {
  $p=Get-Ours; "our programs: $($p.Count)"; $p | % {"  $($_.ProcessId) $($_.Name)"}
  $o=Get-CimInstance Win32_OperatingSystem
  "memory free: {0:N1} of {1:N1} GB, ours use {2:N1} GB" -f ($o.FreePhysicalMemory/1MB),($o.TotalVisibleMemorySize/1MB),(($p | Measure-Object WorkingSetSize -Sum).Sum/1GB)
  "disk free: {0:N0} GB" -f ((Get-PSDrive $r[0]).Free/1GB)
  try { $u=(Get-Counter '\GPU Engine(*)\Utilization Percentage' -ErrorAction Stop).CounterSamples | ? CookedValue -gt 1 | Group-Object {$_.InstanceName -replace '.*pid_(\d+)_.*','$1'}
    $u | % {$id=[int]$_.Name; $n=(Get-Process -Id $id -ErrorAction SilentlyContinue).Name; "graphics load: {0:N0}% {1}" -f ($_.Group | Measure-Object CookedValue -Maximum).Maximum,$n} } catch {'graphics load: unknown'}
  $x=quser 2>$null | Select-Object -Skip 1 | ? {$_ -match 'Active'}; "logged in now: $(@($x).Count)"
  if(Test-Path "$r\watchdog.log"){Get-Content "$r\watchdog.log" -Tail 2}
}
'stop' { Stop-Ours }
'start' {
  $w=Get-Content $info -Raw | ConvertFrom-Json
  if((Get-Ours | ? CommandLine -match 'main\.py').Count -or @(Get-Ours | ? CommandLine -match 'main\.py').Count){
    # the network dropped before, but the server went on. This call only keeps the connection open
    'already running'; while(@(Get-Ours | ? CommandLine -match 'main\.py').Count){Start-Sleep 5}; exit
  }
  if($w.kind -eq 'amd'){$env:HIP_VISIBLE_DEVICES=$w.gpu}else{$env:CUDA_VISIBLE_DEVICES=$w.gpu}
  $more=''; if((Get-CimInstance Win32_OperatingSystem).TotalVisibleMemorySize/1MB -lt 40){$more='--disable-pinned-memory --cache-ram 8'}
  # the owner's work comes first: below 2.5 GB of free memory for about 20 seconds the server stops itself
  $dog=Start-Job -ArgumentList $r -ScriptBlock { param($r); $low=0
    Add-Type -Name P -Namespace W -MemberDefinition '[DllImport("psapi.dll")] public static extern bool EmptyWorkingSet(IntPtr h);'
    $free={(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB}
    $ours={Get-CimInstance Win32_Process | ? {$_.ExecutablePath -and $_.ExecutablePath.StartsWith("$r\",[StringComparison]::OrdinalIgnoreCase)}}
    while($true){ Start-Sleep 4; $f=& $free
      # pages of the model file go back to the system. They are read from disk again when needed
      if($f -lt 6){ & $ours | % {$h=(Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue).Handle; if($h){[void][W.P]::EmptyWorkingSet($h)}}; Start-Sleep 1; $f=& $free }
      if($f -lt 2.5){$low++}else{$low=0}
      if($low -ge 5){ Add-Content "$r\watchdog.log" "$(Get-Date -Format s) stopped, free memory $([math]::Round($f,1)) GB"; & $ours | % {Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue}; $low=0 } } }
  Set-Location $comfy
  cmd /c "`"$py`" main.py --listen 127.0.0.1 --port $Port --reserve-vram $Reserve --disable-api-nodes $($w.attention) $more > ..\server.log 2>&1"
  Stop-Job $dog; 'server ended'; Get-Content "$r\server.log" -Tail 5
}
'remove' {
  if(-not $Yes){throw 'refused: this deletes the whole folder. Ask the owner, then add -Yes'}
  Stop-Ours; Set-Location "$($r.Substring(0,2))\"; Remove-Item $r -Recurse -Force; "deleted: $(-not (Test-Path $r))"
}
}
