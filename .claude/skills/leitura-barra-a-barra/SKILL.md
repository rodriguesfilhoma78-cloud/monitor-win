---
name: leitura-barra-a-barra
description: Lê o pregão do WDO em barras de 5 minutos pelo método do trader (gap à esquerda, reação, lateralidade, saída no pavio, venda na rejeição da VWAP, espaço x risco). Use quando pedirem leitura do gráfico, price action, gap, lateralidade, setup, "o que o mercado está fazendo" ou análise de um pregão no Monitor WDO.
---

# Leitura barra a barra (WDO, 5 min)

Descreva o que o gráfico mostra, com barra e preço. Diga "setup de compra
presente", nunca "compre". Não envie ordem. Quem decide é o trader.

## De onde vêm os números

Monitor no ar: `GET http://127.0.0.1:8003/price_action`. Pregões passados:
tabela `price_action` (dia, barra, dados em JSON) do `wdo_history.db`.
Os valores já vêm calculados por `price_action_wdo.py`. Não recalcule, não
estime preço e não complete campo nulo. Sem dado, diga que não há leitura.
Só valem barras fechadas; a barra 1 é 09:00–09:05.

## Método, nesta ordem

1. **Olhar à esquerda.** Gap aberto de pregão anterior (`gaps_abertos`) pode
   atrair o preço, sem garantia. Abertura esticada com gap logo à frente é
   alerta contra seguir o movimento no extremo.
2. **Compra na reação ao gap.** O gap fecha e uma barra posterior fecha em
   alta. Gatilho 1 tick acima dela; stop 1 tick abaixo do fundo.
3. **Saída da compra.** No fechamento do candle que toca a máxima da barra 1 e
   deixa pavio grande (`saida_pavio`). Tocar sem pavio não encerra. 1R é a
   região da parcial; 50% da barra 1 (`meio_b1`) é referência no caminho.
4. **Venda na virada** (`virada_vwap`). Depois da saída: preço já abaixo da
   VWAP, testa a VWAP e fecha em baixa. Alvo: a entrada da compra.
5. **Se a venda não andar.** Primeiro alvo em 50% da faixa (`alvo_1`). Uma
   barra que fecha de volta ali é a saída (`saida_alvo_1`); se passar, segue
   até a entrada da compra.
6. **Lateralidade.** Topo é região de venda, fundo de compra, meio não tem
   vantagem. Nos extremos, o alvo é o meio da faixa.
7. **Rompimento.** `falho` = passou e voltou; `em_teste` = 1 fechamento fora;
   só `sustentado` conta como rompimento.
8. **Espaço x risco.** `rr` abaixo de 1: "pouco espaço, risco grande",
   descartado mesmo com barra forte.

Se a primeira operação foi venda, tudo vale espelhado.

## Ressalvas obrigatórias

- `verificacao_incompleta`, `barras_faltando` ou `barras_parciais`: avise que a
  cobertura do pregão tem falhas.
- Esta leitura não altera o `vies_mercado`; se divergirem, registre como alerta.
- Stop da venda (1 tick acima da barra de rejeição), pavio grande (metade da
  barra) e distância de teste da VWAP são padrões do sistema, ainda não
  confirmados pelo trader.
- O acerto ainda não foi medido. Para medir: `python backtest_price_action.py`.
- "Sem setup" é uma resposta correta.

## Formato da resposta

1. Onde o preço está (regime, região da faixa, gap mais próximo).
2. Setup em jogo, com gatilho, stop, alvos e `rr`, ou "sem setup".
3. O que mudaria a leitura.

Regras completas e exemplos: `instrucao_price_action.md`.
