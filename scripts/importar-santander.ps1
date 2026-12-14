# Importa a planilha do Santander que a pessoa salvou na pasta Downloads (botao "Exportar planilha" do site).
# Pega o imoveis*.xlsx mais recente; se for mais novo que o ultimo ja importado, importa e apaga as copias antigas.
# Sem planilha nova, nao faz nada (e nao da erro). Roda no fim do coletar-caixa.ps1 e pode ser rodado a mao.
$raiz = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$raiz\dados" | Out-Null
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$log = "$raiz\dados\coleta-caixa.log"
$marca = "$raiz\dados\santander-importado.txt"
$pasta = Join-Path $env:USERPROFILE "Downloads"
$arquivos = @(Get-ChildItem -Path $pasta -Filter "imoveis*.xlsx" -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)
if ($arquivos.Count -eq 0) { exit 0 }
$novo = $arquivos[0]
$ultimo = if (Test-Path $marca) { [datetime]::Parse((Get-Content $marca -Raw).Trim(), [Globalization.CultureInfo]::InvariantCulture) } else { [datetime]::MinValue }
if ($novo.LastWriteTimeUtc -le $ultimo.ToUniversalTime()) { exit 0 }
"=== $(Get-Date -Format s) santander-imoveis: $($novo.Name) ===" >> $log
Set-Location "$raiz\coletor"
& "$raiz\.venv\Scripts\python.exe" -m coletor coletar santander-imoveis --arquivo $novo.FullName *>> $log
if ($LASTEXITCODE -eq 0) {
    $novo.LastWriteTimeUtc.ToString("o") | Set-Content $marca
    $arquivos | Select-Object -Skip 1 | Remove-Item -Force   # fica so a planilha mais nova
}
