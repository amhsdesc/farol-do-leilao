

def test_fontes_com_coleta_local_sao_marcadas_e_o_cli_as_seleciona():
    from coletor import registro
    fontes = registro.carregar()
    locais = {i for i, f in fontes.items() if f.get("coleta") == "local"}
    assert {"sicoob-imoveis", "adriano-piovezan-fonte"} <= locais
    assert "caixa-df" not in locais and "superbid" not in locais
    # Santander: só a planilha baixada à mão (`coleta: manual`); nem a coleta local nem a do GitHub a rodam sozinhas
    assert fontes["santander-imoveis"]["tipo"] == "planilha" and fontes["santander-imoveis"]["coleta"] == "manual"
    assert "santander-imoveis" not in locais
