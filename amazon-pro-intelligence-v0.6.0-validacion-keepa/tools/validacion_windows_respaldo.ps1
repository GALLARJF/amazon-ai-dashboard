<#
 Batería ÚNICA de validación en Windows del respaldo remoto (solo datos sintéticos, sin red, sin credenciales reales,
 sin SMTP ni SP-API; escribe solo bajo %TEMP%\aht_respaldo_val_<id> y lo borra al final).
 Uso (desde la raíz de la app, PowerShell):  powershell -ExecutionPolicy Bypass -File tools\validacion_windows_respaldo.ps1
 Salida: informe en %TEMP%\aht_respaldo_informe_<id>.txt (sin secretos). Código de salida 0 = todo PASS.
#>
param([switch]$ExigirVersiones, [switch]$SanearEntorno)   # -ExigirVersiones: exige Python 3.12 y cryptography 51.0.1 (lo usa el CI de Windows)
$ErrorActionPreference = "Continue"
$app = Split-Path -Parent $PSScriptRoot
$id = Get-Date -Format "yyyyMMdd_HHmmss"
$work = Join-Path $env:TEMP "aht_respaldo_val_$id"
$rep = Join-Path $env:TEMP "aht_respaldo_informe_$id.txt"
New-Item -ItemType Directory -Path $work | Out-Null
$fallos = 0
function Log($m) { $m | Tee-Object -FilePath $rep -Append }
function Paso($n, $ok, $d = "") { if ($ok) { Log "PASS $n $d" } else { $script:fallos++; Log "FAIL $n $d" } }
Set-Location $app
if ($SanearEntorno) {
  # -SanearEntorno (lo usa el procedimiento del operador): ninguna variable heredada de integración/credenciales/intérprete/proxy llega a las pruebas. Solo se registran NOMBRES, nunca valores.
  $patron = '^(AMAZON_PRO_|AWS_|SPAPI|LWA_|KEEPA|OPENAI|ANTHROPIC|H10_|SMTP|ALERT_|RENDER_|GITHUB_TOKEN|GH_TOKEN|PYTHON|PIP_|SSL_CERT|REQUESTS_CA|CURL_CA|HTTP_PROXY|HTTPS_PROXY|ALL_PROXY|NO_PROXY)'
  $quitadas = @(Get-ChildItem Env: | Where-Object { $_.Name -match $patron } | ForEach-Object { $_.Name })
  foreach ($n in $quitadas) { Remove-Item "Env:$n" -ErrorAction SilentlyContinue }
  $env:PATH = $env:PATH   # PATH se conserva (entorno virtual primero)
  Log ("Entorno saneado: variables retiradas (solo nombres): " + $(if ($quitadas.Count) { ($quitadas -join ", ") } else { "ninguna" }))
}
Log "== Versiones =="
if ($env:GITHUB_ACTIONS -eq "true") { Log "ENTORNO: Windows en GitHub Actions (CI). NO sustituye a la verificación en el ordenador real del operador." } else { Log "ENTORNO: ordenador del operador (ejecución local)." }
Log ("Windows: " + [Environment]::OSVersion.VersionString)
if ($env:AHT_COMMIT_VERIFICADO) { Log ("commit verificado (descarga por SHA): " + $env:AHT_COMMIT_VERIFICADO) } else { Log ("git commit: " + (git rev-parse HEAD 2>&1)) }
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { Log "FAIL python no está en PATH"; exit 2 }
Log (& python -c "import sys,sqlite3;print('python',sys.version.split()[0],'| sqlite',sqlite3.sqlite_version)")
if ($ExigirVersiones) {
  $v = (& python -c "import sys,cryptography;print('%d.%d %s'%(sys.version_info[0],sys.version_info[1],cryptography.__version__))" 2>&1)
  Paso "Python 3.12 y cryptography 51.0.1" ($v -eq "3.12 51.0.1") ("(" + $v + ")")
}
$env:TMP = $work; $env:TEMP = $work   # los temporales de SQLite/Python caen en la carpeta de prueba y se auditan
$env:PYTHONUTF8 = "1"                # los diagnósticos incluyen caracteres fuera de la página de códigos de Windows

Log "== 1. Diagnóstico por etapas (con traceback completo si falla) =="
$o = & python tests\diagnostico_respaldo_sqlite.py 2>&1; Log ($o | Out-String); Paso "diagnostico_respaldo_sqlite" ($LASTEXITCODE -eq 0)

Log "== 2. Suites de respaldo =="
foreach ($t in "tests\respaldo_remoto_cierre_test.py", "tests\respaldo_remoto_h1_test.py", "tests\migracion_segura_test.py") {
  $o = & python $t 2>&1; $rc = $LASTEXITCODE; $lineas = @($o | Out-String -Stream)
  $lineas | Where-Object { $_ -match "^(FAIL|Traceback|\w*Error)|\bproblemas\b|\bsalida=" } | ForEach-Object { Log $_ }   # incluye el detalle (problemas/salida) de los check que fallan
  if ($rc -ne 0) { Log "--- últimas 30 líneas de $t (diagnóstico, sin secretos) ---"; $lineas | Select-Object -Last 30 | ForEach-Object { Log $_ } }
  Paso $t ($rc -eq 0) ("(" + (@($lineas | Where-Object { $_ -match "^OK" }).Count) + " OK)")
}

Log "== 2b. Restauración cifrada, integridad SQLite, invalidación de sesiones y revocación simulada =="
foreach ($m in "tools.ensayo_seguridad", "tools.ensayo_incidente_spapi") {
  $o = & python -m $m 2>&1; $o | Where-Object { $_ -match "PASS|FAIL|Traceback|Error" } | Select-Object -Last 4 | ForEach-Object { Log $_ }
  Paso $m ($LASTEXITCODE -eq 0)
}

Log "== 3. ACL real: carpeta restringida aceptada, carpeta accesible a Todos rechazada, permiso temporal retirado =="
$ok = Join-Path $work "ok_dir"; $mal = Join-Path $work "mal_dir"
$o = & python -c "import sys;sys.path[:0]=['tools'];import respaldo_remoto as R;R._preparar_carpeta(sys.argv[1]);print('preparada')" $ok 2>&1; Paso "carpeta nueva restringida" ($LASTEXITCODE -eq 0) ($o -join " ")
Log ((icacls $ok) -join "`n")
New-Item -ItemType Directory -Path $mal | Out-Null; icacls $mal /grant "*S-1-1-0:(OI)(CI)R" | Out-Null
$o = & python -c "import sys;sys.path[:0]=['tools'];import respaldo_remoto as R;R._preparar_carpeta(sys.argv[1])" $mal 2>&1; Paso "carpeta accesible a Todos RECHAZADA" ($LASTEXITCODE -ne 0) ($o -join " ")
icacls $mal /remove "*S-1-1-0" | Out-Null
Paso "permiso temporal Todos retirado" (-not ((icacls $mal) -match "Everyone|Todos|S-1-1-0"))

Log "== 4. Comprobación de que no quedan sesiones ni temporales en la carpeta de prueba =="
$restos = Get-ChildItem $work -Recurse -File | Where-Object { $_.Name -match "\.(parcial|db-wal|db-shm|db-journal)$" }
Paso "sin .parcial/-wal/-shm/-journal residuales" (-not $restos) (($restos | ForEach-Object Name) -join ",")

Log "== Resultado =="
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
Paso "limpieza de la carpeta temporal" (-not (Test-Path $work))
if ($fallos -eq 0) { Log "TODO PASS" } else { Log "FALLOS: $fallos (adjuntar el informe $rep)" }
Log "Informe: $rep"
exit ([int]($fallos -ne 0))
