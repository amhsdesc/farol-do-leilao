# Instala a coleta local (Caixa e, se quiser, Superbid) neste computador. Rode no PowerShell, sem ser administrador:
#   irm https://raw.githubusercontent.com/amhsdesc/farol-do-leilao/master/scripts/instalar-coleta-local.ps1 | iex
# Ou, com o projeto ja baixado:  .\scripts\instalar-coleta-local.ps1
# Nao instala nada fora da pasta do projeto. A senha do banco e pedida na tela e fica so no arquivo .env desta maquina.
$ErrorActionPreference = "Stop"
$pasta = Join-Path $env:USERPROFILE "farol-coleta"
$repo = "https://github.com/amhsdesc/farol-do-leilao.git"

function Passo($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

Passo "1/6 Conferindo Python e Git"
$py = $null
foreach ($c in @("py -3.12", "py -3.11", "py -3", "python")) {
    try { $v = & cmd /c "$c --version 2>&1"; if ($v -match "Python 3\.(1[1-9]|[2-9]\d)") { $py = $c; break } } catch {}
}
if (-not $py) { Write-Host "Falta o Python 3.11 ou mais novo. Instale em https://www.python.org/downloads/ (marque 'Add python.exe to PATH') e rode este comando de novo." -ForegroundColor Yellow; return }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Write-Host "Falta o Git. Instale em https://git-scm.com/download/win e rode este comando de novo." -ForegroundColor Yellow; return }
Write-Host "Python: $py | Git ok"

Passo "2/6 Baixando o projeto em $pasta"
if (Test-Path "$pasta\.git") { git -C $pasta pull --ff-only } else { git clone $repo $pasta }

Passo "3/6 Criando o ambiente"
Set-Location $pasta
if (-not (Test-Path ".venv\Scripts\python.exe")) { & cmd /c "$py -m venv .venv" }
& ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
& ".venv\Scripts\pip.exe" install --quiet -e coletor
Write-Host "Ambiente pronto."

Passo "4/6 Senha do banco"
if (-not (Test-Path ".env")) {
    Write-Host "Cole a DATABASE_URL do Neon (comeca com postgresql://). Nao aparece na tela; so o ponto de insercao anda."
    $seg = Read-Host "DATABASE_URL" -AsSecureString
    $url = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($seg))
    if ($url -notmatch "^postgres(ql)?://") { Write-Host "Isso nao parece uma DATABASE_URL. Rode de novo." -ForegroundColor Yellow; return }
    $r = Read-Host "Tambem coletar a Superbid por aqui? (s/N)"
    $sb = if ($r -match "^[sS]") { "1" } else { "0" }
    "DATABASE_URL=$url`nCONTATO_EMAIL=contato.faroldoleilao@gmail.com`nINTERVALO_MINIMO_SEGUNDOS=2`nRESPEITAR_ROBOTS=1`nFAROL_LOCAL_SUPERBID=$sb" | Set-Content -Encoding ASCII ".env"
    icacls ".env" /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null   # so o seu usuario le o arquivo
    Write-Host ".env criado (so o seu usuario do Windows consegue ler)."
} else { Write-Host ".env ja existe; mantido." }

Passo "5/6 Testando o acesso (nao grava nada)"
$ua = "FarolDoLeilaoBot/0.1 (+agregador de leiloes; contato: contato.faroldoleilao@gmail.com)"
$urls = @(
    "https://venda-imoveis.caixa.gov.br/listaweb/Lista_imoveis_DF.csv",
    "https://offer-query.superbid.net/offers/?portalId=[2,15]&locale=pt_BR&searchType=opened&filter=product.productType.description:imoveis;&pageNumber=1&pageSize=5"
)
foreach ($u in $urls) {
    $res = curl.exe -s -g -o NUL -w "HTTP %{http_code}, %{size_download} bytes" -m 40 -A $ua $u
    Write-Host "$res  $($u.Split('?')[0])"
}
Write-Host "Caixa: 200 com mais de 10 mil bytes = ok. Superbid: 200 com mais de 1 mil bytes = ok."

Passo "6/6 Agendando (a cada 8 horas) e rodando a primeira vez"
& "$pasta\scripts\agendar-caixa.ps1" | Out-Null
Start-ScheduledTask -TaskName "Farol - coleta Caixa"
Write-Host "Primeira coleta iniciada em segundo plano. Acompanhe: Get-Content $pasta\dados\coleta-caixa.log -Tail 20 -Wait"
Write-Host ""
Write-Host "Pronto. Me conte o que apareceu no passo 5 e as ultimas linhas do log." -ForegroundColor Green
