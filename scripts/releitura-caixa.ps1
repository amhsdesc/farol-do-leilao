# Releitura das fichas antigas da Caixa (as que o leitor marcou para ler de novo ou venceram os 30 dias).
# Roda a noite, separada da coleta principal. Precisa do .env com DATABASE_URL.
$raiz = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$raiz\dados" | Out-Null
Set-Location "$raiz\coletor"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:CAIXA_DETALHE_MAX = "2000"
$env:CAIXA_DETALHE_SEGUNDOS = "2400"
$env:FONTE_MAX_SEGUNDOS = "5400"
Remove-Item Env:\CAIXA_DETALHE_PRIORIDADE_MAX -ErrorAction SilentlyContinue
$log = "$raiz\dados\releitura-caixa.log"
"=== $(Get-Date -Format s) ===" >> $log

$trava = New-Object System.Threading.Mutex($false, "FarolColetaCaixa")
try { $comTrava = $trava.WaitOne([TimeSpan]::FromHours(2)) } catch [System.Threading.AbandonedMutexException] { $comTrava = $true }
if (-not $comTrava) { "coleta principal ainda em andamento; fica para amanha" >> $log; exit 0 }
try {
    & "$raiz\.venv\Scripts\python.exe" -m coletor coletar --tipo csv_caixa --limite-minutos 240 *>> $log
    # marca para a coleta principal saber que a releitura esta em dia
    if ($LASTEXITCODE -eq 0) { Get-Date -Format s | Set-Content "$raiz\dados\releitura-caixa.txt" }
} finally {
    $trava.ReleaseMutex()
}
