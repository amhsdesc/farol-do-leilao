# Coleta so a Caixa (27 UFs), para rodar numa maquina com conexao brasileira. Precisa do .env com DATABASE_URL.
$raiz = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$raiz\dados" | Out-Null
Set-Location "$raiz\coletor"
$env:CAIXA_DETALHE_MAX = "2000"
$env:CAIXA_DETALHE_SEGUNDOS = "600"   # 27 UFs em sequencia precisam caber no intervalo de 8 h
$env:FONTE_MAX_SEGUNDOS = "2100"
$log = "$raiz\dados\coleta-caixa.log"
"=== $(Get-Date -Format s) ===" >> $log
& "$raiz\.venv\Scripts\python.exe" -m coletor coletar --tipo csv_caixa *>> $log
& "$raiz\.venv\Scripts\python.exe" -m coletor geocodificar --limite 300 *>> $log
