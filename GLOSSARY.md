# Simulador de Parcelas

Cálculo e conciliação contábil de parcelamentos mensais em reais, sem juros ou com juros compostos pela Tabela Price, garantindo fechamento exato até o centavo.

## Language

**Plano de Parcelamento**:
Conjunto completo de **Parcelas** mensais calculado a partir de um **Principal**, um prazo em meses e uma **Taxa Mensal**, cuja soma fecha exatamente o **Valor Total**.
_Avoid_: Simulação, resultado, orçamento

**Principal**:
Valor monetário financiado, expresso em centavos e estritamente positivo, que serve de base para um **Plano de Parcelamento**.
_Avoid_: Valor, capital, montante

**Taxa Mensal**:
Percentual de juros compostos aplicado mensalmente sobre o **Saldo Devedor**, podendo ser zero em parcelamentos sem juros.
_Avoid_: Taxa, juros mensal, taxa de juros

**Saldo Devedor**:
Parte ainda não amortizada do **Principal** em cada mês do **Plano de Parcelamento**, zerada exatamente no pagamento da **Última Parcela**.
_Avoid_: Saldo restante, dívida

**Parcela**:
Pagamento mensal estritamente positivo em centavos que compõe um **Plano de Parcelamento**, cobrindo amortização do **Principal** e os juros do período.
_Avoid_: Prestação, cota

**Parcela Regular**:
Valor uniforme das primeiras `n - 1` **Parcelas** de um **Plano de Parcelamento** (ou da parcela única quando o prazo é de 1 mês).
_Avoid_: Parcela base, parcela padrão, prestação mensal

**Última Parcela**:
A **Parcela** final de um **Plano de Parcelamento**, ajustada em centavos para zerar exatamente o **Saldo Devedor** e fechar o **Valor Total**.
_Avoid_: Parcela final, parcela de ajuste

**Valor Total**:
Soma exata de todas as **Parcelas** de um **Plano de Parcelamento**; quando a **Taxa Mensal** é zero, coincide exatamente com o **Principal**.
_Avoid_: Total, montante final, total pago

**Total de Juros**:
Diferença entre o **Valor Total** e o **Principal** de um **Plano de Parcelamento**, sempre igual a zero quando a **Taxa Mensal** é zero.
_Avoid_: Juros, encargos, custo financeiro
