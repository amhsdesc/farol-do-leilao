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
# Passada extra para UFs com muita ficha sem detalhe (o teto de 600 s por UF levaria dias para zerar o RJ).
# Liga com uma linha no .env, por exemplo:  FAROL_CAIXA_EXTRA=caixa-rj   (varias UFs separadas por espaco ou virgula).
# Quando o detalhe estiver completo, apague a linha do .env.
if (Test-Path "$raiz\.env") {
    $extra = Select-String -Path "$raiz\.env" -Pattern "^FAROL_CAIXA_EXTRA=(.+)$" | Select-Object -First 1
    if ($extra) {
        $ids = @($extra.Matches[0].Groups[1].Value.Trim() -split "[ ,]+" | Where-Object { $_ })
        $env:CAIXA_DETALHE_SEGUNDOS = "2400"
        $env:FONTE_MAX_SEGUNDOS = "5400"
        & "$raiz\.venv\Scripts\python.exe" -m coletor coletar @ids *>> $log
    }
}
# Superbid tambem por aqui, so se a pessoa escolheu na instalacao (FAROL_LOCAL_SUPERBID=1 no .env)
if ((Test-Path "$raiz\.env") -and (Select-String -Path "$raiz\.env" -Pattern "^FAROL_LOCAL_SUPERBID=1" -Quiet)) {
    & "$raiz\.venv\Scripts\python.exe" -m coletor coletar superbid *>> $log
}
# Fontes marcadas com "coleta: local" no YAML (o site bloqueia os servidores do GitHub): Sicoob, Santander e outras.
# O GitHub as ignora; aqui rodam todas, com teto de 90 min para nao atrasar a Caixa da proxima rodada.
& "$raiz\.venv\Scripts\python.exe" -m coletor coletar --locais --limite-minutos 90 *>> $log

# Fontes que bloqueiam os servidores do GitHub mas respondem a esta conexao (ex.: Sicoob): linha no .env, por exemplo
#   FAROL_LOCAL_FONTES=sicoob-imoveis      (ids separados por espaco ou virgula)
if (Test-Path "$raiz\.env") {
    $locais = Select-String -Path "$raiz\.env" -Pattern "^FAROL_LOCAL_FONTES=(.+)$" | Select-Object -First 1
    if ($locais) {
        $ids = @($locais.Matches[0].Groups[1].Value.Trim() -split "[ ,]+" | Where-Object { $_ })
        & "$raiz\.venv\Scripts\python.exe" -m coletor coletar @ids *>> $log
    }
}
# Santander: importa a planilha mais nova salva em Downloads (se houver); ver scripts/importar-santander.ps1
& "$PSScriptRoot\importar-santander.ps1"
& "$raiz\.venv\Scripts\python.exe" -m coletor geocodificar --limite 300 *>> $log
& "$raiz\.venv\Scripts\python.exe" -m coletor atualizar-busca *>> $log
