"""Testes do price_action_wdo (python -m pytest test_price_action.py).

VIDEO = pregao do video de origem, medido na tela em pixels e convertido
para uma escala de precos ficticia: vale a GEOMETRIA, nao o preco.
"""
import price_action_wdo as pa

# (open, high, low, close) em pixels (y cresce para baixo), barras 1 a 31
_PX = [
    (413, 403, 640, 636), (636, 616, 683, 618), (618, 616, 685, 662),
    (667, 662, 690, 672), (672, 635, 678, 641), (641, 640, 649, 648),
    (648, 580, 660, 585), (581, 520, 592, 524), (524, 523, 546, 545),
    (545, 505, 570, 517), (516, 470, 518, 473), (470, 450, 472, 452),
    (453, 443, 525, 452), (452, 432, 508, 500), (500, 499, 508, 507),
    (510, 506, 588, 565), (567, 566, 625, 624), (625, 624, 650, 648),
    (650, 580, 662, 587), (585, 488, 592, 500), (500, 499, 512, 507),
    (511, 501, 557, 553), (556, 545, 628, 614), (614, 570, 617, 571),
    (570, 535, 590, 536), (536, 508, 540, 510), (510, 474, 520, 476),
    (476, 465, 490, 470), (470, 462, 507, 505), (505, 436, 508, 437),
    (435, 374, 445, 435),
]


def _p(y):
    return 5000 + (700 - y) * 0.5


def _b(n, o, h, l, c, v=None, parcial=False):
    return {"n": n, "o": o, "h": h, "l": l, "c": c, "v": v, "parcial": parcial}


VIDEO = [_b(i, *(_p(y) for y in px)) for i, px in enumerate(_PX, 1)]
GAP_73 = [{"dia": "2026-12-22", "barra": 73, "tipo": "alta",
           "de": _p(690), "ate": _p(630)}]


def _ate(n):
    return pa.analisar(VIDEO[:n], GAP_73)


# ---- pregao do video ------------------------------------------------
def test_barra_3_gap_aberto():
    r = _ate(3)
    assert r["gaps_abertos"][0]["barra"] == 73 and r["setup"] is None


def test_barra_4_fecha_gap_sem_setup():
    r = _ate(4)
    assert r["gaps_abertos"] == []
    assert r["gaps_fechados_hoje"][0]["fechado_na_barra"] == 4
    assert r["setup"] is None


def test_barra_5_setup_compra():
    s = _ate(5)["setup"]
    assert (s["tipo"], s["lado"], s["barra_sinal"]) == ("gap", "compra", 5)
    assert s["gatilho"] == VIDEO[4]["h"] + 0.5
    assert s["stop"] == VIDEO[3]["l"] - 0.5
    assert s["alvo"] == VIDEO[0]["h"]
    assert s["meio_b1"] == (VIDEO[0]["h"] + VIDEO[0]["l"]) / 2
    assert 3.8 < s["rr"] < 4.2 and not s["descartado"]
    assert s["status"] == "aguardando_gatilho"


def test_barra_8_chega_a_50_da_barra_1():
    s = _ate(8)["setup"]
    assert s["status"] == "acionado" and s["atingiu_1r"] and s["atingiu_meio"]
    assert not _ate(7)["setup"]["atingiu_meio"]


def test_barra_31_sai_no_fechamento_do_candle_de_pavio():
    s = _ate(31)["setup"]
    assert _ate(30)["setup"]["status"] == "acionado"
    assert (s["barra_sinal"], s["status"], s["barra_fim"]) == (5, "saida_pavio", 31)
    assert s["preco_saida"] == VIDEO[30]["c"]


def test_barra_19_descartada_por_risco():
    r = _ate(19)
    assert r["regime"] == "lateralidade"
    s = r["outro_sinal"]         # a compra da barra 5 ainda esta em jogo
    assert r["setup"]["barra_sinal"] == 5
    assert (s["tipo"], s["lado"], s["barra_sinal"]) == ("extremo_faixa", "compra", 19)
    assert s["rr"] < 1 and s["descartado"]


def test_barra_31_rompimento_falho_sem_setup_inventado():
    r = _ate(31)
    assert r["rompimento"]["status"] == "falho" and r["rompimento"]["lado"] == "cima"
    assert r["regime"] == "lateralidade" and r["faixa"]["regiao"] == "topo"
    assert r["outro_sinal"] is None


# ---- agregacao ------------------------------------------------------
def _linhas(*itens):
    return [(ts, u, mx, mn, v) for ts, u, mx, mn, v in itens]


def test_numero_barra():
    assert pa.numero_barra("08:59:59") is None
    assert pa.numero_barra("09:00:00") == 1
    assert pa.numero_barra("09:05:00") == 2
    assert pa.numero_barra("18:30:00") is None


def test_agregacao_ohlc_volume_e_barra_em_formacao():
    ls = _linhas(("09:00:02", 10, 10, 10, 100), ("09:02:00", 12, 12, 10, 150),
                 ("09:04:58", 11, 12, 10, 200), ("09:05:02", 9, 12, 9, 230),
                 ("09:09:58", 8, 12, 8, 300), ("09:10:02", 8, 12, 8, 310))
    bs = pa.agregar_barras(ls, "09:10:02")
    assert [b["n"] for b in bs] == [1, 2]
    assert [bs[0][k] for k in "ohlc"] == [10, 12, 10, 11]
    assert bs[1]["v"] == 100 and not bs[0]["parcial"]


def test_extremo_entre_snapshots_entra_na_barra():
    ls = _linhas(("09:00:02", 10, 10, 10, 1), ("09:00:04", 10, 13, 10, 2))
    assert pa.agregar_barras(ls)[0]["h"] == 13


def test_vwap_da_barra_e_a_ultima_valida():
    ls = [("09:00:02", 10, 10, 10, 1, 10.0), ("09:00:04", 10, 10, 10, 2, 11.0),
          ("09:00:06", 10, 10, 10, 3, None)]
    assert pa.agregar_barras(ls)[0]["vwap"] == 11.0


def test_buraco_nao_interpola_e_marca_parcial():
    ls = _linhas(("09:03:00", 10, 12, 9, 1), ("09:04:58", 10, 12, 9, 2),
                 ("09:15:01", 11, 12, 9, 3), ("09:19:59", 11, 12, 9, 4))
    bs = pa.agregar_barras(ls)
    assert [b["n"] for b in bs] == [1, 4] and bs[0]["parcial"]
    r = pa.analisar(bs, [])
    assert r["barras_faltando"] == 2 and r["barra_1"] is None


# ---- gaps / acompanhamento ------------------------------------------
def test_gap_fechado_no_mesmo_dia_nao_sobra():
    bs = [_b(1, 10, 11, 9, 11), _b(2, 11, 16, 11, 16), _b(3, 16, 18, 15, 17)]
    assert pa.achar_gaps(bs, "d")[0]["de"] == 11
    assert pa.achar_gaps(bs + [_b(4, 17, 17, 10, 10)], "d") == []


def test_gap_exige_barras_consecutivas():
    bs = [_b(1, 10, 11, 9, 11), _b(5, 11, 16, 11, 16), _b(6, 16, 18, 15, 17)]
    assert pa.achar_gaps(bs, "d") == []


def _virada(*extra, vwap=5110.0):
    """Barras 32+ ficticias, com VWAP, depois do pregao do video."""
    bs = VIDEO + [{**_b(31 + i, *x), "vwap": vwap} for i, x in enumerate(extra, 1)]
    return [s for s in pa.todos_setups(bs, GAP_73) if s["tipo"] == "virada_vwap"]


CRUZA = (5130, 5131, 5100, 5102)       # perde a VWAP
REJEITA = (5108, 5109, 5098, 5100)     # testa por baixo e fecha em baixa


def test_virada_vende_na_rejeicao_da_vwap_com_alvo_na_entrada_da_compra():
    compra = _ate(31)["setup"]
    assert _virada(CRUZA) == []        # cruzar nao basta, precisa da rejeicao
    s, = _virada(CRUZA, REJEITA)
    assert (s["lado"], s["barra_sinal"], s["status"]) == ("venda", 33, "aguardando_gatilho")
    assert (s["gatilho"], s["stop"]) == (5097.5, 5109.5)
    assert s["alvo"] == compra["gatilho"] and not s["descartado"]
    s, = _virada(CRUZA, REJEITA, (5099, 5100, 5030, 5035))
    assert s["status"] == "alvo" and s["preco_saida"] == compra["gatilho"]


def test_virada_primeiro_alvo_em_50_da_faixa():
    s, = _virada(CRUZA, REJEITA)
    assert s["alvo_1"] == (VIDEO[30]["h"] + VIDEO[3]["l"]) / 2 and 0 < s["rr_1"] < s["rr"]
    # rejeitado ali: sai no fechamento
    s, = _virada(CRUZA, REJEITA, (5099, 5100, 5083, 5095))
    assert (s["status"], s["preco_saida"]) == ("saida_alvo_1", 5095)
    # passou direto: continua buscando a entrada da compra
    s, = _virada(CRUZA, REJEITA, (5099, 5100, 5080, 5082))
    assert s["status"] == "acionado" and s["atingiu_alvo_1"]


def test_virada_que_da_errado_antes_do_primeiro_alvo_sai_no_stop():
    s, = _virada(CRUZA, REJEITA, (5099, 5100, 5095, 5099), (5099, 5112, 5098, 5111))
    assert (s["status"], s["preco_saida"]) == ("stop", s["stop"])


def test_virada_nao_arma_sem_teste_sem_vwap_ou_com_novo_topo():
    assert _virada(CRUZA, (5090, 5092, 5080, 5082)) == []       # longe da VWAP
    assert _virada(CRUZA, REJEITA, vwap=None) == []
    assert _virada((5130, 5170, 5100, 5102), REJEITA) == []     # passou da barra 31


def test_tocar_alvo_sem_pavio_nao_encerra():
    s = pa._acompanhar(_setup(), [_b(6, 12, 21, 12, 21)], True)
    assert s["status"] == "acionado" and s["atingiu_alvo"]
    s = pa._acompanhar(_setup(), [_b(6, 12, 21, 12, 21), _b(7, 20, 26, 19, 20)], True)
    assert (s["status"], s["preco_saida"]) == ("saida_pavio", 20)


def _setup():
    return pa._montar_setup("gap", "compra", _b(5, 10, 12, 10, 12), 9.0, 20.0)


def test_stop_e_alvo_na_mesma_barra_conta_stop():
    assert pa._acompanhar(_setup(), [_b(6, 12, 25, 5, 20)])["status"] == "stop"


def test_cancelado_e_expirado():
    assert pa._acompanhar(_setup(), [_b(6, 11, 12, 8, 9)])["status"] == "cancelado"
    parado = [_b(n, 11, 12, 10, 11) for n in (6, 7, 8)]
    assert pa._acompanhar(_setup(), parado)["status"] == "expirado"


def test_venda_e_espelho_da_compra():
    esp = [_b(b["n"], *(10000 - b[k] for k in ("o", "l", "h", "c"))) for b in VIDEO]
    gap = [{**GAP_73[0], "tipo": "baixa", "de": 10000 - GAP_73[0]["de"],
            "ate": 10000 - GAP_73[0]["ate"]}]
    for n in range(1, 32):
        a, b = _ate(n)["setup"], pa.analisar(esp[:n], gap)["setup"]
        assert (a is None) == (b is None)
        if a:
            assert (a["rr"], a["status"], a["barra_sinal"]) == (b["rr"], b["status"], b["barra_sinal"])
            assert {a["lado"], b["lado"]} == {"compra", "venda"}


def test_sem_barras():
    assert pa.analisar([], []) is None
