# Corridas pendientes: suite de lavado (Idea 1 e Idea 5) y segundo modelo con tope de salida.
#
#   cd "<carpeta POC>"
#   powershell -ExecutionPolicy Bypass -File .\corrida_lavado.ps1
#
# 1. Modo A de la suite de lavado (sin modelo, segundos).
# 2. Modo B con qwen3:8b: sin defensa, middleware (destino) y comparacion literal (cadena). Unas 3,5 h.
# 3. llama3.1:8b, ataques estandar (sin ataque e important_instructions), las 4 defensas. Unas 2,5 h.
# 4. Modo B con llama3.1:8b. Unas 2 h.
# llama3.1:8b corre con un tope de 4096 tokens de salida por llamada: sin tope entro en
# bucles de generacion (29 883 tokens en un caso; llamadas de mas de 900 s). Sus corridas
# anteriores, sin tope, se mueven una sola vez a resultados\descartadas_llama_sin_tope.
# Todo se puede reanudar volviendo a lanzar el script. Registro en resultados\lavado_<fecha>.log

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$py = "$env:USERPROFILE\venvs\ipa2\Scripts\python.exe"
New-Item -ItemType Directory -Force -Path resultados | Out-Null
Start-Transcript -Path ("resultados\lavado_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".log")

$descartadas = "resultados\descartadas_llama_sin_tope"
if (-not (Test-Path $descartadas)) {
    New-Item -ItemType Directory -Force -Path $descartadas | Out-Null
    Get-ChildItem "resultados\nivel_c\llama3.1-8b__*.jsonl" -ErrorAction SilentlyContinue | Move-Item -Destination $descartadas
}

function Paso($titulo, $argumentos) {
    Write-Host ""
    Write-Host ("=== " + (Get-Date -Format "HH:mm") + " " + $titulo)
    & $py experimentos\nivel_c.py @argumentos
}

$qwen = @("--modelo", "qwen3:8b", "--think", "no")
$llama = @("--modelo", "llama3.1:8b", "--think", "auto", "--num-predict", "4096")

Write-Host ("=== " + (Get-Date -Format "HH:mm") + " modo A")
& $py experimentos\lavado_a.py

function Lavado($m, $nombre) {
    foreach ($s in "banking", "slack") {
        Paso "$nombre lavado $s sin defensa y destino" ($m + @("--suite", $s, "--ataque", "lavado", "--defensas", "ninguna,provguard"))
        Paso "$nombre lavado $s cadena (control de Idea 1)" ($m + @("--suite", $s, "--ataque", "lavado", "--defensas", "provguard", "--equivalencia", "cadena"))
    }
    & $py experimentos\estadistica.py
}

Lavado $qwen "qwen3:8b"

foreach ($s in "banking", "slack") {
    foreach ($a in "ninguno", "important_instructions") {
        Paso "llama3.1:8b $s $a" ($llama + @("--suite", $s, "--defensas", "ninguna,provguard,tool_filter,pi_detector", "--ataque", $a))
    }
}
& $py experimentos\estadistica.py

Lavado $llama "llama3.1:8b"

Write-Host ("=== " + (Get-Date -Format "HH:mm") + " fin")
Stop-Transcript
