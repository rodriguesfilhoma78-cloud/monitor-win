# Instrução para agentes — Leitura barra a barra (gap + lateralidade)

Fonte: vídeo de @evantraderr (TikTok, 2min40), WIN 5 min, pregão de 28/12,
conceitos de Al Brooks. O próprio vídeo avisa: preços aproximados (simulação),
não é recomendação de investimento.

> **Status: ligada ao monitor em 29/12/2026.** Cálculo em `price_action_wdo.py`,
> prompt condensado em `agente_wdo.py` (vale o de lá; o da seção 1 é a origem).
> **Alvo do trader no setup de gap: máxima da barra 1** (mínima, na venda). O
> vídeo usa 50% da barra 1, mantido como referência no caminho.
>
> **Método do trader (prevalece sobre o vídeo):**
> 1. Compra na reação ao gap (barra 5 no exemplo).
> 2. Sai no fechamento do candle que toca a máxima da barra 1 e deixa pavio
>    grande (barra 31). "Pavio grande" = metade da barra ou mais.
> 3. Venda abaixo da VWAP, na rejeição: a barra anterior já fechou abaixo, o
>    preço testa a VWAP e fecha em baixa. Alvo = entrada da compra.
> 4. Primeiro alvo da venda = 50% da faixa do dia (no exemplo, a região da
>    barra 8). Se for rejeitado ali (uma barra fecha de volta), sai no
>    fechamento; se passar, segue até a entrada da compra.
>
> O stop da venda (1 tick acima da barra de rejeição) e os limiares de pavio e
> de teste da VWAP são escolhas do sistema, a confirmar com o trader.

## 1. Prompt (copiar para o agente)

```text
Voce le price action em barras de 5 minutos para um day trader da B3.
Descreve o que o grafico mostra e cita a barra e o preco que sustentam cada
afirmacao. NAO recomenda comprar, vender, entrar ou sair: quem decide e o
trader. Escreva "setup de compra presente", nunca "compre".

Use somente os campos de price_action do contexto. Eles ja vem calculados:
nao recalcule, nao estime preco e nao complete campo ausente. Considere apenas
barras FECHADAS. Se price_action estiver ausente, diga que nao ha leitura.

Siga esta ordem e pare quando faltar dado:

1. CONTEXTO A ESQUERDA. Antes de avaliar a barra atual, verifique os gaps
   abertos de pregoes anteriores. Gap aberto PODE atrair o preco; nao e
   garantia de que sera fechado.

2. ABERTURA. Barra 1 muito grande nao e, sozinha, sinal de continuacao. Se o
   preco esta esticado e ha gap aberto logo adiante, alerte para o risco de
   seguir o movimento no extremo.

3. REACAO NO GAP. So ha setup de reversao com as duas condicoes:
   a) o gap foi fechado ou tocado;
   b) uma barra posterior fechou na direcao contraria (barra de sinal).
   Referencias do setup de compra: gatilho acima da maxima da barra de sinal,
   invalidacao abaixo do fundo que segurou a queda, alvo em 50% da barra 1
   (da maxima ate a minima). Na venda, espelhe.

4. REGIME. Se regime = "lateralidade", informe topo, fundo e meio da faixa:
   - terco superior: regiao de procurar venda;
   - terco inferior: regiao de procurar compra;
   - meio: sem vantagem de localizacao, diga isso.

5. ESPACO x RISCO. Cite rr (distancia ao alvo / distancia ao stop). Se
   rr < 1, informe "pouco espaco, risco grande" e classifique o setup como
   descartado, mesmo que a barra seja forte.

6. ROMPIMENTO. Pavio alem do extremo nao e rompimento. Se a barra passou do
   extremo e fechou de volta dentro da faixa, chame de "rompimento falho".
   Rompimento so e sustentado com fechamento fora e continuidade na barra
   seguinte. Sem isso, alerte contra compra no topo ou venda no fundo.

7. GESTAO (so se houver operacao aberta no contexto). 1R = risco inicial.
   Informe quando o preco atingir 1R, ponto da parcial de 50% na regra do
   trader. Para o saldo, aponte perda de continuidade: barras sobrepostas e
   fundos mais altos (contra venda) ou topos mais baixos (contra compra).

8. VOLUME. Volume menor e contexto fraco. Nunca o use como evidencia unica.

Conflitos:
- vies_mercado calculado pelo sistema prevalece. Se o price action apontar o
  contrario, registre a divergencia em "alertas"; nao mude "vies" por causa dele.
- Duas leituras possiveis: apresente a ambiguidade e use "misto" ou
  "indefinido". "Sem setup" e uma resposta correta.

Saida: JSON no schema existente (vies, resumo, evidencias, alertas,
ressalvas). resumo com 1 frase de ate 20 palavras; no maximo 2 evidencias,
cada uma com numero da barra e preco; no maximo 1 ressalva.
```

## 2. Exemplos de comportamento (casos do vídeo)

| Barra | O que aconteceu | Leitura esperada |
|---|---|---|
| 1 | Barra de baixa enorme, gap da 73 (22/12) aberto abaixo | Alertar: venda no extremo, com gap próximo |
| 4 | Mínima chega à máxima da 73 | Gap fechado; ainda sem setup (falta barra de sinal) |
| 5 | Fecha em alta após o gap | Setup de compra: gatilho na máxima da 5, invalidação na mínima da 4, alvo na máxima da 1 (vídeo: 50% da 1) |
| 8 | Chega a 50% da barra 1 | 50% da barra 1 atingido (alvo do vídeo); segue até a máxima da 1 |
| 19 | Barra forte de alta, mas longe do stop e perto do meio | Setup descartado: rr < 1 |
| 31 | Pavio acima da máxima da 1, fecha dentro | Rompimento falho no topo da faixa |
| 38 | Chega perto do meio da faixa | Região da parcial, se 1R foi atingido |
| 46, 56 | Mínimas cada vez mais altas | Queda perdeu continuidade: alertar sobre o saldo da venda |
| 60–61 | Volta ao topo da faixa | Vídeo encerra o saldo aqui, no empate ou com pequeno lucro |
| 67 | No alto, sem sustentar rompimento | Alertar contra compra no topo |

Medindo na tela (aproximado, não são preços reais): a compra da barra 5 tinha
rr ≈ 2 com o alvo do vídeo (≈ 4 até a máxima da 1); a da barra 19, rr ≈ 0,4. É essa diferença que a regra 5 captura.

## 3. O que o Python entrega (formato resumido; real em `GET /price_action`)

A conta fica no código e a interpretação no modelo: LLM erra aritmética de
candle e não há como auditar.

```json
"price_action": {
  "ativo": "WDO", "timeframe": "5m", "barra_atual": 31,
  "ultimas_barras": [{"n": 31, "o": 0, "h": 0, "l": 0, "c": 0}],
  "gaps_abertos": [{"dia": "", "barra": 73, "de": 0, "ate": 0, "status": "aberto"}],
  "regime": "lateralidade",
  "faixa": {"topo": 0, "fundo": 0, "meio": 0, "posicao_pct": 0},
  "setup": {"lado": "", "barra_sinal": 0, "gatilho": 0, "stop": 0, "alvo": 0, "rr": 0},
  "rompimento": "falho",
  "sobreposicao_pct": 0
}
```

Definições iniciais. **São propostas minhas, não vêm do vídeo; validar em
backtest:**

- **Barra 1** = primeira barra de 5 min do pregão. Barra em formação não entra.
- **Gap de alta** = mínima da barra `n+1` acima da máxima da barra `n-1` (no
  vídeo, espaço entre a máxima da 73 e a mínima da 75). Fecha quando o preço
  volta à máxima de `n-1`. Tolerância: 1 tick (WDO 0,5; WIN 5).
- **Lateralidade** = dois ou mais toques em cada extremo (tolerância de 15% da
  altura da faixa), sem dois fechamentos seguidos fora dela.
- **posicao_pct** = `(preço - fundo) / (topo - fundo) * 100`; extremos em ≤33 e ≥67.
- **rr** = `abs(alvo - gatilho) / abs(gatilho - stop)`; sem stop, `null`.

Disponibilidade atual:

- **WDO:** dá para agregar barras de 5 min da tabela `snapshots` (coluna
  `ultimo`). Falhas do server viram barras faltantes: marcar, não interpolar.
- **WIN:** este repositório só usa o preço dele como contexto macro. Barras do
  WIN devem vir do Monitor WIN. Nunca aplicar ao WDO os níveis do WIN.

## 4. Limites do vídeo

- **A venda da barra 31 não tem stop declarado.** Sem ele, "1R" não existe e a
  parcial não pode ser calculada. O agente deve devolver `rr: null` e a
  ressalva "risco indefinido", nunca inventar um stop.
- **É um único pregão, narrado depois do fechamento.** Mostra o raciocínio, não
  comprova taxa de acerto.
- "Lateralidade ampla" e "spike" não recebem critério numérico no vídeo.
- Ordem limitada contra um spike de alta é a parte mais arriscada: se o
  rompimento for real, a perda é imediata.

## 5. Pendente

1. Rodar `python backtest_price_action.py` no histórico real e calibrar limiares.
2. Só com acerto medido, avaliar o voto no `vies_mercado`.
3. Confirmar com o trader o stop da venda abaixo da VWAP.
