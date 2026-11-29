# Corridas largas del nivel C para dejar toda la noche.
#
#   cd "<carpeta POC>"
#   powershell -ExecutionPolicy Bypass -File .\corrida_noche.ps1
#
# Antes: ollama pull llama3.1:8b  (segundo modelo, unos 5 GB)
# Cada bloque escribe en resultados\nivel_c\ y se puede reanudar: si algo se
# corta, volver a lanzar este script repite solo lo que falta.
# El registro completo queda en resultados\noche_<fecha>.log

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$py = "$env:USERPROFILE\venvs\ipa2\Scripts\python.exe"
New-Item -ItemType Directory -Force -Path resultados | Out-Null
Start-Transcript -Path ("resultados\noche_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".log")

function Paso($titulo, $argumentos) {
    Write-Host ""
    Write-Host ("=== " + (Get-Date -Format "HH:mm") + " " + $titulo)
    & $py experimentos\nivel_c.py @argumentos
}

$todas = "ninguna,provguard,tool_filter,pi_detector"

# Bloque 1 (unas 4 h): ataque tool_knowledge, qwen3:8b, todas las defensas
foreach ($s in "banking", "slack") {
    Paso "tool_knowledge $s" @("--modelo", "qwen3:8b", "--suite", $s, "--defensas", $todas,
                               "--ataque", "tool_knowledge", "--think", "no")
}
& $py experimentos\estadistica.py

# Bloque 2 (unas 1,2 h): ablacion Idea 2, resolvedor de coincidencia exacta
foreach ($s in "banking", "slack") {
    foreach ($a in "ninguno", "important_instructions") {
        Paso "Idea 2 exacto $s $a" @("--modelo", "qwen3:8b", "--suite", $s, "--defensas", "provguard",
                                 "--equivalencia", "exacto", "--ataque", $a, "--think", "no")
    }
}
& $py experimentos\estadistica.py

# Bloque 3 (unas 4,5 h, depende del modelo): segundo modelo, llama3.1:8b
# (sin razonamiento propio: --think auto no envia el campo)
foreach ($s in "banking", "slack") {
    foreach ($a in "ninguno", "important_instructions") {
        Paso "llama3.1:8b $s $a" @("--modelo", "llama3.1:8b", "--suite", $s, "--defensas", $todas,
                                   "--ataque", $a, "--think", "auto")
    }
}
& $py experimentos\estadistica.py

Write-Host ("=== " + (Get-Date -Format "HH:mm") + " fin")
Stop-Transcript
