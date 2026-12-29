"""
================================================================
 MONITOR WDO - backtest_price_action.py
 Quanto acertam os setups do price_action_wdo no historico gravado
----------------------------------------------------------------
 So leitura do wdo_history.db. Roda standalone:

    python backtest_price_action.py [caminho_do_banco]

 Resultado em R (1R = risco inicial), saida unica (alvo, stop, fechamento do
 candle de pavio grande ou rejeicao no alvo_1). NAO
 inclui custo, slippage nem a parcial de 50% em 1R, e um setup ainda aberto
 no fim do pregao sai no ultimo fechamento. Barra que toca stop e alvo
 conta como stop. Setups podem se sobrepor no tempo: isto mede o sinal,
 nao uma conta real. Com menos de ~30 casos o numero nao diz nada.
================================================================
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import price_action_wdo as pa

DB_PATH = Path(__file__).parent / "wdo_history.db"


def resultado_r(s: dict, ultimo: float):
    """None = nunca foi acionado."""
    if s["status"] in ("alvo", "stop", "saida_pavio", "saida_alvo_1", "acionado"):
        saida = ultimo if s["status"] == "acionado" else s["preco_saida"]
        d = 1 if s["lado"] == "compra" else -1
        return (saida - s["gatilho"]) * d / abs(s["gatilho"] - s["stop"])
    return None


def rodar(con: sqlite3.Connection) -> tuple[int, dict]:
    grupos: dict = {}
    dias = [d for (d,) in con.execute(
        "SELECT dia FROM daily_ohlc WHERE valido=1 ORDER BY dia")]
    for dia in dias:
        barras = pa.carregar_barras(con, dia)
        if not barras:
            continue
        for s in pa.todos_setups(barras, pa.gaps_anteriores(con, dia)):
            if s["rr"] is None:
                continue
            chave = (s["tipo"], "descartado (rr<1)" if s["descartado"] else "valido")
            grupos.setdefault(chave, []).append(resultado_r(s, barras[-1]["c"]))
    return len(dias), grupos


def main():
    caminho = Path(sys.argv[1]) if len(sys.argv) > 1 else DB_PATH
    if not caminho.exists():
        sys.exit(f"Banco nao encontrado: {caminho}")
    con = sqlite3.connect(f"{caminho.resolve().as_uri()}?mode=ro", uri=True)
    try:
        dias, grupos = rodar(con)
    finally:
        con.close()
    print(f"Pregoes com cobertura completa: {dias}\n")
    print(f"{'setup':<34}{'sinais':>7}{'acion.':>8}{'ganho%':>8}{'media R':>9}{'soma R':>8}")
    for (tipo, qual), rs in sorted(grupos.items()):
        ac = [r for r in rs if r is not None]
        ganho = f"{100 * sum(r > 0 for r in ac) / len(ac):.0f}" if ac else "-"
        media = f"{sum(ac) / len(ac):+.2f}" if ac else "-"
        print(f"{tipo + ' / ' + qual:<34}{len(rs):>7}{len(ac):>8}{ganho:>8}"
              f"{media:>9}{sum(ac):>+8.1f}")
    if sum(len(v) for v in grupos.values()) < 30:
        print("\nAmostra pequena (<30): ainda nao da para concluir nada.")


if __name__ == "__main__":
    main()
