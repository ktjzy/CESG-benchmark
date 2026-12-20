param([string]$Python = 'python')
$ErrorActionPreference='Stop'
$src=Join-Path $PSScriptRoot 'src'
$work=Join-Path $env:TEMP 'snus_v6_build'
$env:PYINSTALLER_CONFIG_DIR=Join-Path $work 'cache'
$env:PYTHONDONTWRITEBYTECODE='1'
New-Item -ItemType Directory -Path $work -Force | Out-Null
& $Python -B -m PyInstaller --noupx --windowed --onefile --noconfirm --name SNUS_Annotation_V6 --icon "$src/assets/snus.ico" --workpath "$work/snus_work" --specpath "$work" --distpath "$work/dist" --add-data "$src/assets/icons;assets/icons" --collect-data certifi --hidden-import PIL.JpegImagePlugin --hidden-import PIL.PngImagePlugin --exclude-module tkinter "$src/main.py"
if($LASTEXITCODE -ne 0){ throw 'Build failed' }
$exe=Join-Path $work 'dist/SNUS_Annotation_V6.exe'
$proc=Start-Process -FilePath $exe -ArgumentList '--self-check' -WindowStyle Hidden -Wait -PassThru
if ($proc.ExitCode -ne 0) {throw 'Self-check failed. See SNUS_V6_check.txt in TEMP.'}
Write-Output $exe
