"""
================================================================
 MONITOR WDO - price_action_wdo.py
 Leitura barra a barra (5 min): gap, lateralidade, rompimento, risco
----------------------------------------------------------------
 Recebe os `snapshots` do dia e devolve o bloco `price_action` que vai pro
 dashboard, pros alertas e pro agente. O calculo e puro; so as funcoes da
 secao BANCO leem o SQLite (compartilhadas por server e backtest).
 A conta fica aqui; a IA so interpreta. Origem das regras e limites do
 metodo: instrucao_price_action.md.

 NAO e recomendacao e NAO vota no vies_mercado: antes disso precisa de
 taxa de acerto medida (backtest_price_action.py).

 Os limiares abaixo sao escolhas iniciais, conferidas so contra o pregao
 do video - calibrar com o backtest.
================================================================
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Iterable, Optional

import casado_wdo   # calendario B3 e vencimento do contrato

BARRA_S       = 300          # 5 minutos
ABERTURA_S    = 9 * 3600     # barra 1 = 09:00-09:05
FIM_S         = 18 * 3600 + 30 * 60
TICK          = 0.5
BORDA_S       = 60           # sem dado por mais que isso na borda = parcial
TOL_EXTREMO   = 0.15         # "toque" = ate 15% da altura da faixa
GAP_MIN_REL   = 0.25         # ignora gap menor que 25% da barra media do dia
JANELA_SINAL  = 3            # barras apos fechar o gap p/ surgir a de sinal
VALIDADE      = 3            # barras apos o sinal p/ o gatilho ser acionado
MIN_BARRAS_FAIXA = 8
RR_MINIMO     = 1.0
DIAS_GAP      = 10           # dias corridos para tras na busca de gaps


def _seg(ts: str) -> int:
    h, m, s = (int(x) for x in ts.split(":"))
    return h * 3600 + m * 60 + s


def numero_barra(ts: str) -> Optional[int]:
    """'09:07:10' -> 2. None fora do pregao."""
    s = _seg(ts)
    if not ABERTURA_S <= s < FIM_S:
        return None
    return (s - ABERTURA_S) // BARRA_S + 1


# ----------------------------------------------------------------
# BARRAS
# ----------------------------------------------------------------
def agregar_barras(linhas: Iterable[tuple], agora: Optional[str] = None) -> list[dict]:
    """(ts, ultimo, maxima_dia, minima_dia, volume_dia) em ordem -> barras.

    O numero da barra vem do relogio, entao um buraco do server aparece como
    numero faltando (nao interpola). Com `agora`, descarta a barra ainda em
    formacao. Se a max/min DO DIA mudou entre dois snapshots, o extremo
    aconteceu ali e entra na barra mesmo sem snapshot naquele preco.
    """
    barras: dict[int, dict] = {}
    ant = None
    for ts, ultimo, mx, mn, vol in linhas:
        if ultimo is None or not ts:
            continue
        n = numero_barra(ts)
        if n is None:
            continue
        s = _seg(ts)
        if (n == 1 and ant and vol is not None and ant["v"] is not None
                and vol < ant["v"]):
            # volume caiu na abertura: o que veio antes era o RTD ainda com os
            # valores do pregao anterior
            barras.clear()
            ant = None
        hi = lo = ultimo
        if ant and s - ant["s"] <= 10:
            if mx is not None and ant["mx"] is not None and mx > ant["mx"]:
                hi = max(hi, mx)
            if mn is not None and ant["mn"] is not None and mn < ant["mn"]:
                lo = min(lo, mn)
        b = barras.get(n)
        if b is None:
            barras[n] = b = {"n": n, "o": ultimo, "h": hi, "l": lo, "c": ultimo,
                             "_ini": s, "_fim": s, "_v0": ant["v"] if ant else None,
                             "_v1": vol}
        else:
            b["h"], b["l"] = max(b["h"], hi), min(b["l"], lo)
            b["c"], b["_fim"], b["_v1"] = ultimo, s, vol
        ant = {"s": s, "mx": mx, "mn": mn, "v": vol}

    limite = _seg(agora) if agora else None
    saida = []
    for n in sorted(barras):
        b = barras[n]
        ini = ABERTURA_S + (n - 1) * BARRA_S
        if limite is not None and ini + BARRA_S > limite:
            continue
        v0, v1 = b.pop("_v0"), b.pop("_v1")
        b["v"] = v1 - v0 if v0 is not None and v1 is not None and v1 >= v0 else None
        b["parcial"] = (b.pop("_ini") - ini > BORDA_S
                        or ini + BARRA_S - b.pop("_fim") > BORDA_S)
        saida.append(b)
    return saida


# ----------------------------------------------------------------
# GAPS (3 barras: n-1 e n+1 nao se sobrepoem)
# ----------------------------------------------------------------
def achar_gaps(barras: list[dict], dia: str) -> list[dict]:
    """Gaps deixados num pregao e ainda abertos no fim dele.

    `de` = lado que FECHA o gap (extremo da barra n-1); `ate` = outro lado.
    `barra` = n-1, a referencia usada no video ("maxima da 73").
    """
    if len(barras) < 3:
        return []
    media = sum(b["h"] - b["l"] for b in barras) / len(barras)
    minimo = max(2 * TICK, GAP_MIN_REL * media)
    gaps = []
    for i in range(len(barras) - 2):
        a, m, c = barras[i:i + 3]
        if c["n"] - a["n"] != 2 or a["parcial"] or m["parcial"] or c["parcial"]:
            continue
        if c["l"] - a["h"] >= minimo:
            g = {"dia": dia, "barra": a["n"], "tipo": "alta", "de": a["h"], "ate": c["l"]}
        elif a["l"] - c["h"] >= minimo:
            g = {"dia": dia, "barra": a["n"], "tipo": "baixa", "de": a["l"], "ate": c["h"]}
        else:
            continue
        if not any(fecha_gap(g, b["h"], b["l"]) for b in barras[i + 3:]):
            gaps.append(g)
    return gaps


def fecha_gap(g: dict, maxima: float, minima: float) -> bool:
    """Tolerancia de 1 tick ("praticamente no ultimo tick")."""
    if g["tipo"] == "alta":
        return minima <= g["de"] + TICK
    return maxima >= g["de"] - TICK


# ----------------------------------------------------------------
# FAIXA / REGIME / ROMPIMENTO
# ----------------------------------------------------------------
def _toques(barras: list[dict], topo: float, fundo: float) -> tuple[int, int]:
    """Toques separados: so conta de novo depois de o preco cruzar o meio."""
    alt, meio = topo - fundo, (topo + fundo) / 2
    lim_t, lim_f = topo - TOL_EXTREMO * alt, fundo + TOL_EXTREMO * alt
    qt = qf = 0
    livre_t = livre_f = True
    for b in barras:
        if b["l"] < meio:
            livre_t = True
        if b["h"] > meio:
            livre_f = True
        if b["h"] >= lim_t and livre_t:
            qt, livre_t = qt + 1, False
        if b["l"] <= lim_f and livre_f:
            qf, livre_f = qf + 1, False
    return qt, qf


def _rompimento(barras: list[dict]) -> Optional[dict]:
    """Compara as 2 ultimas barras com a faixa formada ANTES delas."""
    if len(barras) < MIN_BARRAS_FAIXA:
        return None
    ref, (p, u) = barras[:-2], barras[-2:]
    topo, fundo = max(b["h"] for b in ref), min(b["l"] for b in ref)
    for lado, nivel, passou, fora in (
            ("cima", topo, lambda b: b["h"] > topo, lambda b: b["c"] > topo),
            ("baixo", fundo, lambda b: b["l"] < fundo, lambda b: b["c"] < fundo)):
        if fora(u):
            status = "sustentado" if fora(p) else "em_teste"
        elif passou(u) or fora(p):
            status = "falho"
        else:
            continue
        return {"lado": lado, "nivel": nivel, "status": status}
    return None


def ler_faixa(barras: list[dict]) -> Optional[dict]:
    if len(barras) < MIN_BARRAS_FAIXA:
        return None
    topo, fundo = max(b["h"] for b in barras), min(b["l"] for b in barras)
    if topo <= fundo:
        return None
    pos = 100 * (barras[-1]["c"] - fundo) / (topo - fundo)
    qt, qf = _toques(barras, topo, fundo)
    romp = _rompimento(barras)
    if romp and romp["status"] == "sustentado":
        regime = "rompimento"
    elif qt >= 2 and qf >= 2:
        regime = "lateralidade"
    else:
        regime = "indefinido"
    return {"regime": regime, "rompimento": romp,
            "faixa": {"topo": topo, "fundo": fundo, "meio": (topo + fundo) / 2,
                      "posicao_pct": round(pos, 1),
                      "regiao": ("topo" if pos >= 67 else
                                 "fundo" if pos <= 33 else "meio"),
                      "toques_topo": qt, "toques_fundo": qf}}


# ----------------------------------------------------------------
# SETUPS
# ----------------------------------------------------------------
def _montar_setup(tipo: str, lado: str, sinal: dict, extremo: float,
                  alvo: Optional[float], meio: Optional[float] = None) -> dict:
    """`meio` = referencia no caminho do alvo (50% da barra 1), so informativa."""
    d = 1 if lado == "compra" else -1
    gatilho = (sinal["h"] if d > 0 else sinal["l"]) + d * TICK
    stop = extremo - d * TICK
    risco = abs(gatilho - stop)
    if alvo is not None and (alvo - gatilho) * d <= 0:
        alvo = None                    # alvo ja ficou para tras
    if alvo is None or meio is None or (meio - gatilho) * d <= 0:
        meio = None
    rr = round(abs(alvo - gatilho) / risco, 2) if alvo is not None else None
    return {"tipo": tipo, "lado": lado, "barra_sinal": sinal["n"],
            "gatilho": gatilho, "stop": stop, "alvo": alvo, "meio_b1": meio,
            "um_r": gatilho + d * risco, "rr": rr,
            "descartado": rr is None or rr < RR_MINIMO}


def _acompanhar(s: dict, depois: list[dict]) -> dict:
    """Status do setup nas barras seguintes ao sinal.

    Se a mesma barra toca stop e alvo, nao da pra saber a ordem: conta stop.
    """
    d = 1 if s["lado"] == "compra" else -1
    acionado = atingiu_1r = atingiu_meio = False
    status, barra_fim = "aguardando_gatilho", None
    for b in depois:
        favor, contra = (b["h"], b["l"]) if d > 0 else (b["l"], b["h"])
        bateu_stop = (contra - s["stop"]) * d <= 0
        if not acionado:
            if (favor - s["gatilho"]) * d >= 0:
                acionado, status = True, "acionado"
            elif bateu_stop:
                status, barra_fim = "cancelado", b["n"]
                break
            elif b["n"] - s["barra_sinal"] >= VALIDADE:
                status, barra_fim = "expirado", b["n"]
                break
            else:
                continue
        if bateu_stop:
            status, barra_fim = "stop", b["n"]
            break
        if (favor - s["um_r"]) * d >= 0:
            atingiu_1r = True
        if s["meio_b1"] is not None and (favor - s["meio_b1"]) * d >= 0:
            atingiu_meio = True
        if s["alvo"] is not None and (favor - s["alvo"]) * d >= 0:
            status, barra_fim = "alvo", b["n"]
            break
    return {**s, "status": status, "atingiu_1r": atingiu_1r,
            "atingiu_meio": atingiu_meio, "barra_fim": barra_fim}


def _setups_gap(barras: list[dict], gaps: list[dict]) -> list[dict]:
    """Gap de pregao anterior fecha hoje + barra POSTERIOR reage contra.

    Alvo = extremo oposto da barra 1 (maxima na compra, minima na venda):
    escolha do trader em 29/12/2026. O video usa 50% da barra 1, que fica
    como referencia no caminho (meio_b1).
    """
    b1 = barras[0] if barras and barras[0]["n"] == 1 and not barras[0]["parcial"] else None
    meio = (b1["h"] + b1["l"]) / 2 if b1 else None
    saida = {}
    for g in gaps:
        k = next((i for i, b in enumerate(barras) if fecha_gap(g, b["h"], b["l"])), None)
        if k is None:
            continue
        lado = "compra" if g["tipo"] == "alta" else "venda"
        for j in range(k + 1, min(k + 1 + JANELA_SINAL, len(barras))):
            b = barras[j]
            if (b["c"] > b["o"]) if lado == "compra" else (b["c"] < b["o"]):
                trecho = barras[k:j + 1]
                ext = (min(x["l"] for x in trecho) if lado == "compra"
                       else max(x["h"] for x in trecho))
                alvo = b1 and (b1["h"] if lado == "compra" else b1["l"])
                s = _montar_setup("gap", lado, b, ext, alvo, meio)
                s["gap"] = {"dia": g["dia"], "barra": g["barra"], "de": g["de"]}
                # dois gaps fechados juntos dao o mesmo sinal: conta 1 vez
                saida[(lado, b["n"])] = _acompanhar(s, barras[j + 1:])
                break
    return list(saida.values())


def _setups_extremo(barras: list[dict]) -> list[dict]:
    """Lateralidade: barra testa o extremo e fecha contra ele; alvo = meio."""
    saida = []
    for i in range(MIN_BARRAS_FAIXA - 1, len(barras)):
        ate = barras[:i + 1]
        f = ler_faixa(ate)
        if not f or f["regime"] != "lateralidade":
            continue
        fx, b = f["faixa"], barras[i]
        tol = TOL_EXTREMO * (fx["topo"] - fx["fundo"])
        if b["l"] <= fx["fundo"] + tol and b["c"] > b["o"]:
            s = _montar_setup("extremo_faixa", "compra", b, fx["fundo"], fx["meio"])
        elif b["h"] >= fx["topo"] - tol and b["c"] < b["o"]:
            s = _montar_setup("extremo_faixa", "venda", b, fx["topo"], fx["meio"])
        else:
            continue
        saida.append(_acompanhar(s, barras[i + 1:]))
    return saida


def todos_setups(barras: list[dict], gaps: list[dict]) -> list[dict]:
    return sorted(_setups_gap(barras, gaps) + _setups_extremo(barras),
                  key=lambda s: s["barra_sinal"])


def _setup_atual(setups: list[dict], n: int) -> Optional[dict]:
    """O setup em jogo; senao, o que acabou de aparecer ou de terminar."""
    vivos = [s for s in setups if not s["descartado"]
             and s["status"] in ("aguardando_gatilho", "acionado")]
    if vivos:
        return vivos[-1]
    recentes = [s for s in setups
                if n - (s["barra_sinal"] if s["descartado"]
                        else s["barra_fim"] or s["barra_sinal"]) <= 1]
    return recentes[-1] if recentes else None


# ----------------------------------------------------------------
# CONTINUIDADE / VOLUME
# ----------------------------------------------------------------
def _sobreposicao(barras: list[dict]) -> Optional[int]:
    """% medio de sobreposicao entre barras vizinhas (ultimas 6)."""
    v = []
    for a, b in zip(barras[-6:], barras[-5:]):
        menor = min(a["h"] - a["l"], b["h"] - b["l"])
        if menor > 0:
            v.append(max(0.0, min(a["h"], b["h"]) - max(a["l"], b["l"])) / menor)
    return round(100 * sum(v) / len(v)) if v else None


def _pivos(barras: list[dict]) -> dict:
    """Compara os 2 ultimos fundos/topos (pivo = extremo entre 2 barras de
    cada lado)."""
    fundos, topos = [], []
    for i in range(2, len(barras) - 2):
        viz = barras[i - 2:i] + barras[i + 1:i + 3]
        if barras[i]["l"] < min(b["l"] for b in viz):
            fundos.append(barras[i])
        if barras[i]["h"] > max(b["h"] for b in viz):
            topos.append(barras[i])

    def _dir(p, k):
        if len(p) < 2 or p[-1][k] == p[-2][k]:
            return None
        return {"direcao": "subindo" if p[-1][k] > p[-2][k] else "caindo",
                "barras": [p[-2]["n"], p[-1]["n"]], "precos": [p[-2][k], p[-1][k]]}
    return {"fundos": _dir(fundos, "l"), "topos": _dir(topos, "h")}


def _volume_rel(barras: list[dict]) -> Optional[float]:
    v = [b["v"] for b in barras if b["v"] is not None]
    if len(v) < 12 or sum(v) <= 0:
        return None
    return round((sum(v[-6:]) / 6) / (sum(v) / len(v)), 2)


# ----------------------------------------------------------------
# PACOTE
# ----------------------------------------------------------------
def analisar(barras: list[dict], gaps: list[dict]) -> Optional[dict]:
    """barras FECHADAS de hoje + gaps abertos de pregoes anteriores."""
    if not barras:
        return None
    u = barras[-1]
    abertos, fechados = [], []
    for g in gaps:
        k = next((b["n"] for b in barras if fecha_gap(g, b["h"], b["l"])), None)
        if k is None:
            abertos.append({**g, "distancia": abs(u["c"] - g["de"])})
        else:
            fechados.append({**g, "fechado_na_barra": k})
    abertos.sort(key=lambda g: g["distancia"])
    f = ler_faixa(barras) or {"regime": "indefinido", "rompimento": None, "faixa": None}
    setups = todos_setups(barras, gaps)
    atual = _setup_atual(setups, u["n"])
    # sinal nascido nesta barra que nao e o setup em jogo (ex.: um descartado
    # enquanto outro ainda esta acionado) - sem isto ele passaria calado
    novo = next((s for s in setups if s["barra_sinal"] == u["n"] and s is not atual), None)
    b1 = barras[0]
    b1_ok = b1["n"] == 1 and not b1["parcial"]
    return {
        "ativo": "WDO", "timeframe": "5m", "barra_atual": u["n"],
        "barra_1": ({k: b1[k] for k in "ohlc"} | {"meio": (b1["h"] + b1["l"]) / 2}
                    if b1_ok else None),
        "ultimas_barras": [{k: b[k] for k in ("n", "o", "h", "l", "c")}
                           for b in barras[-4:]],
        "gaps_abertos": abertos[:3],
        "gaps_fechados_hoje": fechados[-2:],
        **f,
        "setup": atual,
        "outro_sinal": novo,
        "sobreposicao_pct": _sobreposicao(barras),
        "pivos": _pivos(barras),
        "volume_rel": _volume_rel(barras),
        "barras_faltando": u["n"] - len(barras),
        "barras_parciais": sum(b["parcial"] for b in barras),
    }


# ----------------------------------------------------------------
# ALERTAS (o que mudou de uma barra para a outra)
# ----------------------------------------------------------------
def _px(v: float) -> str:
    return f"{v:,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")


def novidades(antes: Optional[dict], agora: dict) -> list[dict]:
    """[{tipo, msg}] do que apareceu nesta barra. Sem `antes` (server acabou de
    subir no meio do dia) fica quieto, para nao alertar coisa velha."""
    n = agora["barra_atual"]
    if antes is None and n != 1:
        return []
    antes = antes or {}
    saida = []

    def add(tipo, msg):
        saida.append({"tipo": tipo, "msg": f"Barra {n}: {msg}"})

    b1 = agora["barra_1"]
    if n == 1 and b1:
        lado = "baixa" if b1["c"] < b1["o"] else "alta"
        frente = [g for g in agora["gaps_abertos"]
                  if (g["de"] < b1["c"]) == (lado == "baixa")]
        if frente:
            g = frente[0]
            add("gap", f"abertura de {lado} com gap aberto logo a frente em "
                       f"{_px(g['de'])} (barra {g['barra']} de {g['dia'][8:]}/{g['dia'][5:7]})")

    ja = {(g["dia"], g["barra"]) for g in antes.get("gaps_fechados_hoje", [])}
    for g in agora["gaps_fechados_hoje"]:
        if (g["dia"], g["barra"]) not in ja:
            add("gap", f"fechou o gap de {_px(g['de'])} (barra {g['barra']} de "
                       f"{g['dia'][8:]}/{g['dia'][5:7]}); observar reacao")

    if agora["regime"] == "lateralidade" and antes.get("regime") != "lateralidade":
        f = agora["faixa"]
        add("regime", f"lateralidade entre {_px(f['fundo'])} e {_px(f['topo'])}, "
                      f"meio em {_px(f['meio'])}")

    r, ra = agora["rompimento"], antes.get("rompimento")
    if r and (not ra or (r["lado"], r["status"]) != (ra["lado"], ra["status"])):
        txt = {"falho": "rompimento falho", "em_teste": "rompimento em teste",
               "sustentado": "rompimento sustentado"}[r["status"]]
        add("rompimento", f"{txt} para {r['lado']} em {_px(r['nivel'])}")

    sa = antes.get("setup")
    for s in filter(None, (agora["setup"], agora["outro_sinal"])):
        mesmo = sa and all(s[k] == sa[k] for k in ("tipo", "lado", "barra_sinal"))
        if not mesmo and s["descartado"]:
            rr = "sem alvo a frente" if s["rr"] is None else \
                f"rr {s['rr']:.2f}".replace(".", ",") + ", pouco espaco e risco grande"
            add("setup_descartado", f"sinal de {s['lado']} descartado ({rr})")
        elif not mesmo and s["status"] in ("aguardando_gatilho", "acionado"):
            add("setup", f"setup de {s['lado']} presente: gatilho {_px(s['gatilho'])}, "
                         f"invalidacao {_px(s['stop'])}, alvo {_px(s['alvo'])}, "
                         + f"rr {s['rr']:.2f}".replace(".", ","))
        elif mesmo and not s["descartado"]:
            if s["status"] != sa["status"]:
                add("setup_status", f"setup de {s['lado']} da barra {s['barra_sinal']}: "
                    + {"acionado": "gatilho atingido", "alvo": "alvo atingido",
                       "stop": "invalidado no stop", "cancelado": "cancelado antes do gatilho",
                       "expirado": "expirou sem gatilho"}[s["status"]])
            if s["atingiu_1r"] and not sa["atingiu_1r"]:
                add("setup_status", f"setup de {s['lado']} chegou a 1R ({_px(s['um_r'])}), "
                                    "regiao da parcial")
            if s["atingiu_meio"] and not sa["atingiu_meio"]:
                add("setup_status", f"setup de {s['lado']} chegou a 50% da barra 1 "
                                    f"({_px(s['meio_b1'])})")
    return saida


# ----------------------------------------------------------------
# BANCO (leitura de `snapshots` e `daily_ohlc`)
# ----------------------------------------------------------------
def carregar_barras(con: sqlite3.Connection, dia: str,
                    agora: Optional[str] = None) -> list[dict]:
    return agregar_barras(con.execute(
        "SELECT ts, ultimo, maxima, minima, volume FROM snapshots "
        "WHERE dia=? ORDER BY ts, id", (dia,)), agora)


def gaps_anteriores(con: sqlite3.Connection, hoje: str) -> list[dict]:
    """Gaps de pregoes anteriores ainda abertos na abertura de `hoje`.

    So olha o MESMO contrato: na rolagem o preco salta e o gap antigo perde
    o sentido. `verificacao_incompleta` = houve pregao sem dado no caminho,
    entao o gap pode ter fechado sem o server ver.
    """
    d0 = date.fromisoformat(hoje)
    venc = casado_wdo.vencimento_frente(d0)
    dias = [d for d in (d0 - timedelta(days=i) for i in range(DIAS_GAP, 0, -1))
            if casado_wdo._e_dia_util(d) and casado_wdo.vencimento_frente(d) == venc]
    abertos: list[dict] = []
    for d in dias:
        iso = d.isoformat()
        barras = carregar_barras(con, iso)
        if not barras:
            for g in abertos:
                g["verificacao_incompleta"] = True
            continue
        hs, ls = [b["h"] for b in barras], [b["l"] for b in barras]
        # maxima/minima oficiais do RTD cobrem trechos em que o server caiu
        oficial = con.execute("SELECT maxima, minima, valido FROM daily_ohlc "
                              "WHERE dia=?", (iso,)).fetchone()
        if oficial and None not in oficial[:2]:
            hs.append(oficial[0])
            ls.append(oficial[1])
        abertos = [g for g in abertos if not fecha_gap(g, max(hs), min(ls))]
        novos = achar_gaps(barras, iso)
        if not (oficial and oficial[2]):
            for g in abertos + novos:
                g["verificacao_incompleta"] = True
        abertos += novos
    return abertos
