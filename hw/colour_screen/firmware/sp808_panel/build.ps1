# Build, and with -Port COMx also flash. Example: .\build.ps1 -Port COM7
param([string]$Port = "", [switch]$Small)      # -Small = the 3.5" ILI9488 instead of the 4.0" ST7796S
$env:PATH += ";C:\Windows\System32\WindowsPowerShell\v1.0"
$fqbn = "esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,PartitionScheme=custom,CDCOnBoot=cdc,LoopCore=0,EventsCore=0"
$out = Join-Path $PSScriptRoot ($Small ? "..\build_35" : "..\build")
$flags = "-DSCREEN_40=" + ($Small ? 0 : 1)
arduino-cli compile -b $fqbn --warnings default --build-property upload.maximum_size=4194304 --build-property compiler.optimization_flags=-O2 --build-property "compiler.cpp.extra_flags=$flags" --output-dir $out $PSScriptRoot
if ($LASTEXITCODE) { exit 1 }
if ($Port) { arduino-cli upload -b $fqbn -p $Port --input-dir $out $PSScriptRoot }
