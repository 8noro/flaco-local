# Instala FLACo! Local para tu usuario.  Con -Quitar lo desinstala.
param([switch]$Quitar)
$ErrorActionPreference = "Stop"
$src  = $PSScriptRoot
$base = Join-Path $env:LOCALAPPDATA "Programs\FLACoLocal"
$lnk  = Join-Path ([Environment]::GetFolderPath("Programs")) "FLACo! Local.lnk"

if ($Quitar) {
  Remove-Item $base, $lnk -Recurse -Force -ErrorAction SilentlyContinue
  Write-Host "Listo. Tus ajustes y playlists quedan en $env:APPDATA\flaco-local y $env:LOCALAPPDATA\flaco-local."
  exit
}

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
  throw "Falta Python. Instalalo con:  winget install Python.Python.3.12   y volvé a correr este instalador."
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  Write-Host "Instalando ffmpeg..."
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
}

if (-not (Test-Path "$env:ProgramFiles\VideoLAN\VLC\libvlc.dll")) {
  Write-Host "Instalando VLC (FLACo! usa su motor para los DVD; no se abre)..."
  winget install --id VideoLAN.VLC -e --accept-source-agreements --accept-package-agreements
}

# si está abierta (aunque sea en la bandeja), cerrarla: si no, sigue andando la versión vieja
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -like "*$base*flaco.py*" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force $base | Out-Null
foreach ($d in "local", "flaco_core", ".update", "widget") { Remove-Item (Join-Path $base $d) -Recurse -Force -ErrorAction SilentlyContinue }
Copy-Item "$src\flaco.py", "$src\actualizador.py", "$src\local", "$src\flaco_core", "$src\widget", "$src\flaco-local-ctl", "$src\paquetes-arch.txt", "$src\requirements-windows.txt" $base -Recurse -Force
# tus plugins pasan a data\addons (antes vivían dentro de la app); los incluidos se reemplazan
$add = "$env:LOCALAPPDATA\flaco-local\data\addons"
New-Item -ItemType Directory -Force $add | Out-Null
Get-ChildItem "$base\plugins" -ErrorAction SilentlyContinue | ForEach-Object {
  if (-not (Test-Path "$src\plugins\$($_.Name)") -and -not (Test-Path "$add\$($_.Name)")) { Move-Item $_.FullName $add }
}
Remove-Item "$base\plugins" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item "$src\plugins" $base -Recurse -Force

py -3 -m venv "$base\venv"
& "$base\venv\Scripts\python.exe" -m pip install --quiet -r "$base\requirements-windows.txt"
if ($LASTEXITCODE -ne 0) { throw "pip no pudo instalar las librerías." }

$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = "$base\venv\Scripts\pythonw.exe"
$s.Arguments = "-X utf8 `"$base\flaco.py`""
$s.WorkingDirectory = $base
$s.IconLocation = "$base\local\icon.ico"
$s.Save()

Write-Host ""
Write-Host "Listo: buscá «FLACo! Local» en el menú Inicio."
Write-Host "IMPORTANTE: activá el Modo de desarrollador de Windows (Configuración, buscá «desarrollador»)."
Write-Host "Sin eso, FLACo! no puede armar la biblioteca (usa enlaces simbólicos)."
