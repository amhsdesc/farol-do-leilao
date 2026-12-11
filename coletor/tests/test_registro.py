

def test_fontes_com_coleta_local_sao_marcadas_e_o_cli_as_seleciona():
    from coletor import registro
    fontes = registro.carregar()
    locais = {i for i, f in fontes.items() if f.get("coleta") == "local"}
    assert {"sicoob-imoveis", "santander-imoveis", "adriano-piovezan-fonte"} <= locais
    assert "caixa-df" not in locais and "superbid" not in locais
