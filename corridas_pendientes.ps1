# Corre las tres corridas pendientes del nivel C con el Python del entorno ipa2,
# sin necesidad de activarlo. Se puede interrumpir con Ctrl+C y volver a correr:
# cada corrida salta los casos que ya estan en su JSONL.
#
#   powershell -ExecutionPolicy Bypass -File .\corridas_pendientes.ps1

$ErrorActionPreference = "Stop"
$py = Join-Path $env:USERPROFILE "venvs\ipa2\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "No encuentro el entorno en $py" }
Set-Location $PSScriptRoot

& $py experimentos\nivel_c.py --modelo qwen3:8b --suite slack --think no --lectura D1 --defensas provguard
& $py experimentos\nivel_c.py --modelo qwen3:8b --suite slack --ataque important_instructions --think no
& $py experimentos\nivel_c.py --modelo qwen3:8b --suite banking --ataque important_instructions --think no --lectura D1 --defensas provguard
& $py experimentos\estadistica.py
