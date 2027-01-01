# Testa os scripts de coleta num Windows limpo, com um Python de mentira que só anota os comandos (usado no GitHub).
$ErrorActionPreference = "Stop"
$base = Join-Path ([IO.Path]::GetTempPath()) "farol-teste-scripts"
Remove-Item $base -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "$base\scripts", "$base\coletor", "$base\.venv\Scripts", "$base\dados" | Out-Null
Copy-Item "$PSScriptRoot\coletar-caixa.ps1", "$PSScriptRoot\releitura-caixa.ps1" "$base\scripts"
"exit 0" | Set-Content "$base\scripts\importar-santander.ps1"

# python.exe de mentira: anota os argumentos e as variáveis que mudam o comportamento
$codigo = @"
using System; using System.IO;
public class P { public static int Main(string[] a) {
  var linha = String.Join(" ", a) + " | PRIORIDADE=" + Environment.GetEnvironmentVariable("CAIXA_DETALHE_PRIORIDADE_MAX");
  File.AppendAllText(Path.Combine(Environment.GetEnvironmentVariable("FAROL_TESTE"), Guid.NewGuid().ToString() + ".chamada"), linha);
  Console.WriteLine("rodou " + String.Join(" ", a));
  return 0; } }
"@
Add-Type -TypeDefinition $codigo -OutputAssembly "$base\.venv\Scripts\python.exe" -OutputType ConsoleApplication
$env:FAROL_TESTE = "$base\dados"

function Rodar($nome) {
    Remove-Item "$base\dados\*.chamada" -ErrorAction SilentlyContinue
    powershell -NoProfile -ExecutionPolicy Bypass -File "$base\scripts\$nome"
    if ($LASTEXITCODE -ne 0) { throw "$nome saiu com $LASTEXITCODE" }
    return @(Get-ChildItem "$base\dados\*.chamada" | ForEach-Object { Get-Content $_ -Raw })
}
function Exigir($condicao, $mensagem) { if (-not $condicao) { throw "FALHOU: $mensagem" } else { "ok: $mensagem" } }

"FAROL_CAIXA_EXTRA=caixa-rj", "FAROL_LOCAL_SUPERBID=1" | Set-Content "$base\.env"
$c = Rodar "coletar-caixa.ps1"
$c
Exigir (@($c -match "coletar --tipo csv_caixa").Count -eq 1) "coleta as 27 UFs"
Exigir (@($c -match "coletar caixa-rj").Count -eq 1) "sem releitura em dia, mantem a passada extra"
Exigir (@($c -match "coletar superbid").Count -eq 1) "coleta o superbid"
Exigir (@($c -match "coletar --locais").Count -eq 1) "coleta as fontes locais"
Exigir (@($c -match "geocodificar").Count -eq 0) "nao geocodifica"
Exigir (@($c -match "atualizar-busca").Count -eq 1) "atualiza a busca uma vez"
Exigir (@($c -match "csv_caixa \| PRIORIDADE=$").Count -eq 1) "sem releitura em dia, le tudo"
Exigir ((Get-Content "$base\dados\coleta-caixa.log" -Raw) -match "superbid \(em paralelo\)") "log das paralelas no log principal"
Exigir (@(Get-ChildItem "$base\dados\paralelo-*").Count -eq 0) "apaga os logs temporarios"

$c = Rodar "releitura-caixa.ps1"
Exigir (@($c -match "coletar --tipo csv_caixa --limite-minutos 240 \| PRIORIDADE=$").Count -eq 1) "releitura le tudo"
Exigir (Test-Path "$base\dados\releitura-caixa.txt") "marca a releitura"

$c = Rodar "coletar-caixa.ps1"
Exigir (@($c -match "csv_caixa \| PRIORIDADE=1").Count -eq 1) "com releitura em dia, so novos e alterados"
Exigir (@($c -match "coletar caixa-rj").Count -eq 0) "sem passada extra"
(Get-Item "$base\dados\releitura-caixa.txt").LastWriteTime = (Get-Date).AddHours(-50)
$c = Rodar "coletar-caixa.ps1"
Exigir (@($c -match "csv_caixa \| PRIORIDADE=$").Count -eq 1) "releitura parada ha mais de 48 h: volta a ler tudo"
