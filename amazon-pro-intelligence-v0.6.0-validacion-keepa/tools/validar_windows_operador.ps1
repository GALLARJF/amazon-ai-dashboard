<#
 Validación en Windows para el operador (José). SOLO datos sintéticos; no usa secretos ni red de Amazon; no toca tu instalación de Python ni tus carpetas.
 Todo ocurre en %TEMP%\AHT_VALIDACION_<id> (entorno virtual propio, descarga del commit exacto) y se borra al terminar; solo queda el informe.
 Uso:  powershell -ExecutionPolicy Bypass -File validar_windows_operador.ps1 -Commit <SHA completo de 40 caracteres>
 Requisitos: Python 3.12 (lanzador "py -3.12") y Git para Windows (aporta openssl) o cualquier openssl en PATH.
#>
param([Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$Commit)
$ErrorActionPreference = "Stop"
$id = Get-Date -Format "yyyyMMdd_HHmmss"
$raiz = Join-Path $env:TEMP "AHT_VALIDACION_$id"
$informe = Join-Path $env:TEMP "AHT_VALIDACION_RESULTADO_$id.txt"
function Fin($ok, $msg) { Write-Host ""; Write-Host $msg -ForegroundColor $(if ($ok) { "Green" } else { "Red" }); exit $(if ($ok) { 0 } else { 1 }) }
function Limpiar($t) { ($t -replace [regex]::Escape($env:USERPROFILE), "%USERPROFILE%") -replace [regex]::Escape($env:USERNAME), "<usuario>" }
try {
  # 1. Requisitos (mensajes comprensibles, sin instalar nada por ti)
  $pyOk = $false; try { $v = & py -3.12 -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null; $pyOk = ($v -eq "3.12") } catch {}
  if (-not $pyOk) { Fin $false "FALTA Python 3.12. Instálalo desde python.org (puede convivir con tu versión actual) y vuelve a ejecutar. No se ha modificado nada." }
  $ossl = (Get-Command openssl -ErrorAction SilentlyContinue)
  if (-not $ossl) { foreach ($p in "$env:ProgramFiles\Git\usr\bin", "$env:ProgramFiles\Git\mingw64\bin") { if (Test-Path "$p\openssl.exe") { $env:PATH = "$p;$env:PATH"; $ossl = $true } } }
  if (-not $ossl) { Fin $false "FALTA openssl. Instala Git para Windows (incluye openssl) y vuelve a ejecutar. No se ha modificado nada." }
  New-Item -ItemType Directory -Path $raiz | Out-Null
  # 2. Descarga EXACTA del commit (el SHA es la identidad; si el SHA no existe, falla)
  $zip = Join-Path $raiz "src.zip"
  Invoke-WebRequest -UseBasicParsing -Uri "https://codeload.github.com/GALLARJF/amazon-ai-dashboard/zip/$Commit" -OutFile $zip
  Expand-Archive -Path $zip -DestinationPath $raiz -Force
  $src = Get-ChildItem $raiz -Directory | Where-Object { $_.Name -like "amazon-ai-dashboard-*" } | Select-Object -First 1
  if (-not $src -or -not $src.Name.EndsWith($Commit)) { Fin $false "La descarga no corresponde al commit pedido. Abortado." }
  $app = Get-ChildItem $src.FullName -Directory -Filter "amazon-pro-intelligence-*" | Select-Object -First 1
  # 3. Entorno virtual PROPIO con versiones fijadas (no toca tu Python)
  & py -3.12 -m venv (Join-Path $raiz "venv")
  $py = Join-Path $raiz "venv\Scripts\python.exe"
  & $py -m pip install --quiet --disable-pip-version-check --require-hashes --only-binary=:all: -r (Join-Path $app.FullName "requirements-ci-hashes.txt")
  if ($LASTEXITCODE -ne 0) { Fin $false "No se pudo instalar cryptography 51.0.1 en el entorno temporal (¿sin Internet o proxy?). No se ha modificado nada fuera de %TEMP%." }
  $env:PATH = (Join-Path $raiz "venv\Scripts") + ";" + $env:PATH
  $env:AHT_COMMIT_VERIFICADO = $Commit
  # 4. Batería (usa datos sintéticos propios; borra sus temporales)
  Push-Location $app.FullName
  $salida = & powershell -NoProfile -ExecutionPolicy Bypass -File "tools\validacion_windows_respaldo.ps1" -ExigirVersiones 2>&1 | Out-String
  $rc = $LASTEXITCODE
  Pop-Location
  $res = @("AHT · validación Windows en el ordenador del operador", "commit: $Commit", "fecha: $(Get-Date -Format s)", "resultado: $(if ($rc -eq 0) {'PASS'} else {'FAIL'})", "", (Limpiar $salida))
  Set-Content -Path $informe -Value $res -Encoding UTF8
  Remove-Item -Recurse -Force $raiz -ErrorAction SilentlyContinue
  Write-Host (Limpiar $salida)
  Fin ($rc -eq 0) ("RESULTADO: $(if ($rc -eq 0) {'PASS'} else {'FAIL'}). Informe (sin secretos) en: " + $informe + "`nEnvía el contenido de ese archivo; no contiene contraseñas ni datos reales.")
} catch {
  Set-Content -Path $informe -Value @("AHT · validación Windows", "commit: $Commit", "resultado: FAIL (error del procedimiento)", (Limpiar ($_ | Out-String))) -Encoding UTF8
  Remove-Item -Recurse -Force $raiz -ErrorAction SilentlyContinue
  Fin $false ("ERROR del procedimiento (no de la aplicación). Informe en: " + $informe)
}
