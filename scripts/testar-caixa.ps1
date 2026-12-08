# Pergunta uma vez: a Caixa responde ao NOSSO robo (identificado pelo nome) a partir desta conexao?
# Nao grava nada. Uso:  .\scripts\testar-caixa.ps1 -Contato voce@exemplo.com
param([Parameter(Mandatory = $true)][string]$Contato)
$agente = "FarolDoLeilaoBot/0.1 (+agregador de leiloes; contato: $Contato)"
$base = "https://venda-imoveis.caixa.gov.br"
foreach ($u in "$base/listaweb/Lista_imoveis_DF.csv", "$base/sistema/detalhe-imovel.asp?hdnimovel=8444407106520") {
    $r = curl.exe -s -o NUL -w "HTTP %{http_code}, %{size_download} bytes" -m 30 -A $agente $u
    Write-Host "$r  $u"
}
