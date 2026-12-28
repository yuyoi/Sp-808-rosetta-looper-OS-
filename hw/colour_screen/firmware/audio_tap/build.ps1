# Build, and with -Port COMx also flash. Example: .\build.ps1 -Port COM7
param([string]$Port = "")
$env:PATH += ";C:\Windows\System32\WindowsPowerShell\v1.0"
$fqbn = "esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,CDCOnBoot=cdc"
$out = Join-Path $PSScriptRoot "..\build_audio"
arduino-cli compile -b $fqbn --warnings default --output-dir $out $PSScriptRoot
if ($LASTEXITCODE) { exit 1 }
if ($Port) { arduino-cli upload -b $fqbn -p $Port --input-dir $out $PSScriptRoot }
