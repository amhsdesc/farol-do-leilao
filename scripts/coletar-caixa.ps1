# Coleta so a Caixa (27 UFs), para rodar numa maquina com conexao brasileira. Precisa do .env com DATABASE_URL.
$raiz = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$raiz\dados" | Out-Null
Set-Location "$raiz\coletor"
# o Python do Windows escreve o log em cp1252 e quebra na seta "->" das mensagens; UTF-8 resolve
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:CAIXA_DETALHE_MAX = "2000"
$env:CAIXA_DETALHE_SEGUNDOS = "600"   # 27 UFs em sequencia precisam caber no intervalo de 8 h
$env:FONTE_MAX_SEGUNDOS = "3600"
$log = "$raiz\dados\coleta-caixa.log"
"=== $(Get-Date -Format s) ===" >> $log
& "$raiz\.venv\Scripts\python.exe" -m coletor coletar --tipo csv_caixa *>> $log
# Superbid tambem por aqui, so se a pessoa escolheu na instalacao (FAROL_LOCAL_SUPERBID=1 no .env)
if ((Test-Path "$raiz\.env") -and (Select-String -Path "$raiz\.env" -Pattern "^FAROL_LOCAL_SUPERBID=1" -Quiet)) {
    & "$raiz\.venv\Scripts\python.exe" -m coletor coletar superbid *>> $log
}
& "$raiz\.venv\Scripts\python.exe" -m coletor geocodificar --limite 300 *>> $log
& "$raiz\.venv\Scripts\python.exe" -m coletor atualizar-busca *>> $log
