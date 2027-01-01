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
$python = "$raiz\.venv\Scripts\python.exe"
"=== $(Get-Date -Format s) ===" >> $log

function Ler-Env($nome) {
    if (-not (Test-Path "$raiz\.env")) { return $null }
    $m = Select-String -Path "$raiz\.env" -Pattern "^$nome=(.+)$" | Select-Object -First 1
    if ($m) { return $m.Matches[0].Groups[1].Value.Trim() }
    return $null
}

# uma coleta da Caixa por vez: espera a releitura noturna terminar (ate 4 h) para uma nao gravar por cima da outra
$trava = New-Object System.Threading.Mutex($false, "FarolColetaCaixa")
try { $comTrava = $trava.WaitOne([TimeSpan]::FromHours(4)) } catch [System.Threading.AbandonedMutexException] { $comTrava = $true }

# Se a releitura noturna rodou nas ultimas 48 h, a rodada principal le so ficha nova ou com preco alterado.
# Sem ela (nao agendada ou parada), a rodada principal continua lendo tudo, como antes.
$marca = "$raiz\dados\releitura-caixa.txt"
$temReleitura = (Test-Path $marca) -and (((Get-Date) - (Get-Item $marca).LastWriteTime).TotalHours -lt 48)
if ($temReleitura) { $env:CAIXA_DETALHE_PRIORIDADE_MAX = "1" } else { Remove-Item Env:\CAIXA_DETALHE_PRIORIDADE_MAX -ErrorAction SilentlyContinue }

# a busca do site e atualizada uma vez so, no fim
$env:SEM_ATUALIZAR_BUSCA = "1"

# Sites diferentes rodam ao mesmo tempo; o intervalo minimo de cada site continua o mesmo.
function Iniciar-EmParalelo($nome, $argumentos) {
    $saida = "$raiz\dados\paralelo-$nome.log"
    $p = Start-Process -FilePath $python -ArgumentList $argumentos -NoNewWindow -PassThru `
        -RedirectStandardOutput $saida -RedirectStandardError "$saida.erros"
    return @{ nome = $nome; processo = $p; saida = $saida }
}
$paralelos = @()
# Superbid tambem por aqui, so se a pessoa escolheu na instalacao (FAROL_LOCAL_SUPERBID=1 no .env)
if ((Ler-Env "FAROL_LOCAL_SUPERBID") -eq "1") { $paralelos += Iniciar-EmParalelo "superbid" "-m coletor coletar superbid" }
# Fontes marcadas com "coleta: local" no YAML (o site bloqueia os servidores do GitHub), com teto de 90 min
$paralelos += Iniciar-EmParalelo "locais" "-m coletor coletar --locais --limite-minutos 90"

& $python -m coletor coletar --tipo csv_caixa *>> $log
# Passada extra para UFs com muita ficha sem detalhe. Liga com uma linha no .env, por exemplo:
#   FAROL_CAIXA_EXTRA=caixa-rj   (varias UFs separadas por espaco ou virgula).
# Com a releitura noturna em dia ela nao e necessaria.
$extra = Ler-Env "FAROL_CAIXA_EXTRA"
if ($extra -and -not $temReleitura) {
    $ids = @($extra -split "[ ,]+" | Where-Object { $_ })
    $env:CAIXA_DETALHE_SEGUNDOS = "2400"
    $env:FONTE_MAX_SEGUNDOS = "5400"
    & $python -m coletor coletar @ids *>> $log
}
if ($comTrava) { $trava.ReleaseMutex() }

foreach ($x in $paralelos) {
    $x.processo.WaitForExit()
    "--- $($x.nome) (em paralelo) ---" >> $log
    foreach ($arquivo in @($x.saida, "$($x.saida).erros")) {
        if (Test-Path $arquivo) {
            Get-Content $arquivo -Encoding UTF8 >> $log
            Remove-Item $arquivo -Force
        }
    }
}

# Fontes que bloqueiam os servidores do GitHub mas respondem a esta conexao: linha no .env, por exemplo
#   FAROL_LOCAL_FONTES=sicoob-imoveis      (ids separados por espaco ou virgula)
$locais = Ler-Env "FAROL_LOCAL_FONTES"
if ($locais) {
    $ids = @($locais -split "[ ,]+" | Where-Object { $_ })
    & $python -m coletor coletar @ids *>> $log
}
# Santander: importa a planilha mais nova salva em Downloads (se houver); ver scripts/importar-santander.ps1
& "$PSScriptRoot\importar-santander.ps1"
# A geocodificacao fica com o GitHub (a cada 8 h); aqui so atualiza a busca.
& $python -m coletor atualizar-busca *>> $log
