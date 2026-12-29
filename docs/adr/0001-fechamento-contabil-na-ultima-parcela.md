# Fechamento contábil na última parcela

Todo **Plano de Parcelamento** fecha exatamente até o centavo na **Última Parcela**, mantendo `n - 1` **Parcelas Regulares** uniformes e garantindo que a soma de todas as **Parcelas** seja sempre igual ao **Valor Total**. A `0%` a.m., a **Parcela Regular** é truncada em centavos (`ROUND_DOWN`) e a **Última Parcela** absorve os centavos residuais para igualar o **Principal**; com **Taxa Mensal** positiva, aplica-se amortização Tabela Price mês a mês com juros mensais arredondados (`ROUND_HALF_UP`) e **Parcela Regular** pela PMT teórica arredondada (`ROUND_HALF_UP`), recuando em passos de `R$ 0,01` apenas se necessário para evitar quitação antecipada do **Saldo Devedor** antes da `n`-ésima parcela.

## Considered Options

- **Parcela fixa (`n × PMT arredondada`) com juros positivos**: mantinha `12 × R$ 94,56 = R$ 1.134,72` em `R$ 1.000 / 12x a 2%`, mas criava duas regras contábeis distintas entre `0%` e `> 0%` e permitia `Valor Total < Principal` em taxas muito pequenas (ex.: `R$ 100 / 3x a 0,001%` gerava `R$ 99,99`).
- **Distribuição de `R$ 0,01` nas primeiras ou últimas `r` parcelas em `0%`**: limitava a diferença entre parcelas a `R$ 0,01`, mas exigia múltiplos valores distintos ao longo do cronograma e quebrava a simetria com a amortização Price (onde apenas a **Última Parcela** varia).
- **Ajuste concentrado na 1ª parcela**: padrão comum em faturas de cartão, mas diverge do fluxo de amortização em que o ajuste de saldo acontece no encerramento do contrato.
- **Sempre `ROUND_DOWN` na PMT com juros positivos**: evitava a maioria das quitações antecipadas, mas aumentava o desvio da **Última Parcela** nos casos comuns (ex.: `11 × R$ 94,55 + R$ 94,68` em vez de `11 × R$ 94,56 + R$ 94,54`) e ainda exigia recuo em prazos longos com juros mensais que arredondam para `R$ 0,00`.

## Consequences

- Em `R$ 1.000,00` em `12x` a `2%` a.m., o **Valor Total** passa de `R$ 1.134,72` (`12 × R$ 94,56`) para `R$ 1.134,70` (`11 × R$ 94,56` + **Última Parcela** de `R$ 94,54`) e o **Total de Juros** para `R$ 134,70`.
- Em `R$ 100,00` em `3x` a `0%` a.m., o plano fecha sem divergência como `2 × R$ 33,33` + **Última Parcela** de `R$ 33,34` (**Valor Total** `R$ 100,00`).
- O contrato exige **Principal** estritamente em centavos (`>= R$ 0,01`) e suficiente para cobrir ao menos `R$ 0,01` por **Parcela** (`principal >= numero_parcelas × R$ 0,01`), eliminando parcelas zeradas ou negativas.
