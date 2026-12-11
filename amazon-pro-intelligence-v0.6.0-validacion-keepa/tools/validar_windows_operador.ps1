<#
 Validación en Windows para el operador (José). SOLO datos sintéticos; no usa secretos ni red de Amazon; no toca tu instalación de Python ni tus carpetas.
 Todo ocurre en %TEMP%\AHT_VALIDACION_<id> (entorno virtual propio, descarga del commit exacto) y se borra al terminar; solo queda el informe, SIEMPRE (también si falla antes de empezar).
 Uso:  powershell -ExecutionPolicy Bypass -File validar_windows_operador.ps1 -Commit <SHA completo de 40 caracteres>
 Requisitos: Python 3.12 (lanzador "py -3.12") y Git para Windows (aporta openssl) o cualquier openssl en PATH.
#>
param([Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$Commit, [switch]$ProbarLimpiezaFallida)
$ErrorActionPreference = "Stop"
$id = Get-Date -Format "yyyyMMdd_HHmmss"
$raiz = Join-Path $env:TEMP "AHT_VALIDACION_$id"
$informe = Join-Path $env:TEMP "AHT_VALIDACION_RESULTADO_$id.txt"
$resultado = "FAIL"; $motivo = ""; $salida = ""; $rc = 1
function Limpiar($t) { ($t -replace [regex]::Escape($env:USERPROFILE), "%USERPROFILE%") -replace [regex]::Escape($env:USERNAME), "<usuario>" }
function Parar($msg) { throw [System.InvalidOperationException]::new($msg) }
$retiradas = @(); $lock = $null
try {
  # 0. ENTORNO LIMPIO ANTES de invocar Python, venv o pip: lista blanca de variables del sistema (todo lo demás se retira del proceso; solo se registran NOMBRES).
  #    Los proxies se conservan únicamente para la descarga/instalación (la batería los retira después). La configuración heredada de pip (PIP_*, pip.ini) queda anulada además con --isolated.
  $permitidas = @('SystemRoot','windir','SystemDrive','TEMP','TMP','USERPROFILE','APPDATA','LOCALAPPDATA','ProgramFiles','ProgramFiles(x86)','ProgramW6432','CommonProgramFiles','CommonProgramFiles(x86)','CommonProgramW6432','ProgramData','ALLUSERSPROFILE','PUBLIC','ComSpec','PATHEXT','PATH','OS','PROCESSOR_ARCHITECTURE','PROCESSOR_IDENTIFIER','PROCESSOR_LEVEL','PROCESSOR_REVISION','NUMBER_OF_PROCESSORS','USERNAME','USERDOMAIN','USERDOMAIN_ROAMINGPROFILE','COMPUTERNAME','HOMEDRIVE','HOMEPATH','LOGONSERVER','SESSIONNAME','PSModulePath','DriverData','HTTP_PROXY','HTTPS_PROXY','NO_PROXY','ALL_PROXY')
  foreach ($e in @(Get-ChildItem Env:)) { if ($permitidas -notcontains $e.Name) { $retiradas += $e.Name; [Environment]::SetEnvironmentVariable($e.Name, $null, "Process") } }
  # 1. Requisitos (mensajes comprensibles, sin instalar nada por ti)
  $pyOk = $false; try { $v = & py -3.12 -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null; $pyOk = ($v -eq "3.12") } catch {}
  if (-not $pyOk) { Parar "FALTA Python 3.12. Instálalo desde python.org (puede convivir con tu versión actual) y vuelve a ejecutar. No se ha modificado nada." }
  $ossl = (Get-Command openssl -ErrorAction SilentlyContinue)
  if (-not $ossl) { foreach ($p in "$env:ProgramFiles\Git\usr\bin", "$env:ProgramFiles\Git\mingw64\bin") { if (Test-Path "$p\openssl.exe") { $env:PATH = "$p;$env:PATH"; $ossl = $true } } }
  if (-not $ossl) { Parar "FALTA openssl. Instala Git para Windows (incluye openssl) y vuelve a ejecutar. No se ha modificado nada." }
  New-Item -ItemType Directory -Path $raiz | Out-Null
  # 2. Descarga EXACTA del commit (el SHA es la identidad; si el SHA no existe, falla)
  $zip = Join-Path $raiz "src.zip"
  try { Invoke-WebRequest -UseBasicParsing -Uri "https://codeload.github.com/GALLARJF/amazon-ai-dashboard/zip/$Commit" -OutFile $zip } catch { Parar "No se pudo descargar el commit $Commit (¿SHA inexistente o sin Internet?)." }
  Expand-Archive -Path $zip -DestinationPath $raiz -Force
  $src = Get-ChildItem $raiz -Directory | Where-Object { $_.Name -like "amazon-ai-dashboard-*" } | Select-Object -First 1
  if (-not $src -or -not $src.Name.EndsWith($Commit)) { Parar "La descarga no corresponde al commit pedido. Abortado." }
  $app = Get-ChildItem $src.FullName -Directory -Filter "amazon-pro-intelligence-*" | Select-Object -First 1
  # 3. Entorno virtual PROPIO con versiones fijadas y hashes (no toca tu Python)
  & py -3.12 -I -m venv (Join-Path $raiz "venv")
  if ($LASTEXITCODE -ne 0) { Parar "No se pudo crear el entorno virtual temporal." }
  $py = Join-Path $raiz "venv\Scripts\python.exe"
  & $py -I -m pip --isolated install --quiet --disable-pip-version-check --no-input --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -r (Join-Path $app.FullName "requirements-ci-hashes.txt")
  if ($LASTEXITCODE -ne 0) { Parar "No se pudo instalar cryptography 51.0.1 en el entorno temporal (¿sin Internet o proxy?). No se ha modificado nada fuera de %TEMP%." }
  $env:PATH = (Join-Path $raiz "venv\Scripts") + ";" + $env:PATH
  $env:AHT_COMMIT_VERIFICADO = $Commit
  # 4. Batería con el entorno heredado SANEADO (la propia batería retira variables de credenciales/integración/intérprete/proxy y registra solo sus nombres)
  Push-Location $app.FullName
  try { $salida = & powershell -NoProfile -ExecutionPolicy Bypass -File "tools\validacion_windows_respaldo.ps1" -ExigirVersiones -SanearEntorno 2>&1 | Out-String; $rc = $LASTEXITCODE } finally { Pop-Location }
  $resultado = $(if ($rc -eq 0) { "PASS" } else { "FAIL" })
  # Prueba controlada de fallo de limpieza: un bloqueo REAL de fichero hace fallar el borrado en Windows (solo con -ProbarLimpiezaFallida)
  if ($ProbarLimpiezaFallida) { $lock = [System.IO.File]::Open((Join-Path $raiz "bloqueo.tmp"), "Create", "ReadWrite", "None") }
} catch {
  $resultado = "FAIL"; $motivo = "ERROR del procedimiento (no de la aplicación): " + $_.Exception.Message
} finally {
  $limpieza = "completa"
  try { if (Test-Path $raiz) { Remove-Item -Recurse -Force $raiz -ErrorAction Stop } } catch { $limpieza = "INCOMPLETA (borra a mano: $raiz)" }
  if ($lock) { $lock.Dispose() }
  # Un PASS nunca es incondicional: si queda residuo (puede incluir bases sintéticas o claves de prueba), el resultado es FAIL y se avisa
  if ($limpieza -ne "completa") { $resultado = "FAIL"; $motivo = ($motivo + " LIMPIEZA INCOMPLETA: quedan ficheros temporales en $raiz; bórralos a mano antes de repetir.").Trim() }
  $res = @("AHT · validación Windows en el ordenador del operador", "commit: $Commit", "fecha: $(Get-Date -Format s)", "resultado: $resultado", "limpieza del entorno temporal: $limpieza", "variables de entorno retiradas antes de ejecutar Python (solo nombres): $(if ($retiradas.Count) { $retiradas -join ', ' } else { 'ninguna' })")
  if ($motivo) { $res += @("", (Limpiar $motivo)) }
  if ($salida) { $res += @("", (Limpiar $salida)) }
  Set-Content -Path $informe -Value $res -Encoding UTF8
}
if ($salida) { Write-Host (Limpiar $salida) }
if ($motivo) { Write-Host (Limpiar $motivo) -ForegroundColor Red }
Write-Host ""
Write-Host ("RESULTADO: $resultado. Informe (sin secretos) en: $informe`nEnvía el contenido de ese archivo; no contiene contraseñas ni datos reales.") -ForegroundColor $(if ($resultado -eq "PASS") { "Green" } else { "Red" })
exit $(if ($resultado -eq "PASS") { 0 } else { 1 })
