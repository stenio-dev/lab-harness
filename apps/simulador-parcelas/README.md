# Simulador de Parcelas

Mini-app piloto em Python 3 (somente biblioteca padrao) para calculo de **Planos de Parcelamento** mensais sem juros (`0%` a.m.) ou com juros compostos (`> 0%` a.m., amortizacao pela Tabela Price), garantindo fechamento contabil exato na **Ultima Parcela**.

Veja o vocabulario canonico em [GLOSSARY.md](../../GLOSSARY.md) e o racional da regra de fechamento em [ADR 0001](../../docs/adr/0001-fechamento-contabil-na-ultima-parcela.md).

## Estrutura

- `src/simulador.py`: logica de calculo e interface de linha de comando (CLI)
- `tests/test_simulador.py`: testes unitarios com `unittest`

## Regras de contrato

- **Principal** (`--valor`): estritamente em centavos (no maximo 2 casas decimais, `>= R$ 0.01`) e suficiente para ao menos `R$ 0.01` por parcela (`valor >= parcelas * 0.01`).
- **Fechamento contabil**: a soma de todas as parcelas e sempre igual ao **Valor Total** (`sum(parcelas) == valor_total`).
- **Taxa 0% a.m.**: **Parcela Regular** truncada em centavos (`ROUND_DOWN`) e **Ultima Parcela** absorvendo os centavos residuais, mantendo **Valor Total** igual ao **Principal**.
- **Taxa > 0% a.m.**: amortizacao Tabela Price mes a mes com juros mensais arredondados (`ROUND_HALF_UP`) e **Ultima Parcela** zerando o **Saldo Devedor**.
- **Saida da CLI**: exibe `Valor da parcela` quando todas as parcelas sao iguais; quando ha ajuste de centavos, exibe `Parcela regular (<n-1>x)` e `Ultima parcela`.

## Como executar

A partir da raiz do repositorio:

### Sem juros (0% a.m.) — divisao exata

```bash
python3 apps/simulador-parcelas/src/simulador.py --valor 1200 --parcelas 12 --taxa 0
```

### Sem juros (0% a.m.) — fechamento na ultima parcela

```bash
python3 apps/simulador-parcelas/src/simulador.py --valor 100 --parcelas 3 --taxa 0
```

Saida esperada:

```text
Valor principal: R$ 100.00
Parcelas: 3x
Taxa mensal: 0%
Parcela regular (2x): R$ 33.33
Ultima parcela: R$ 33.34
Valor total: R$ 100.00
Total de juros: R$ 0.00
```

### Com juros mensais (> 0% a.m.)

```bash
python3 apps/simulador-parcelas/src/simulador.py --valor 1000 --parcelas 12 --taxa 2
```

Saida esperada:

```text
Valor principal: R$ 1000.00
Parcelas: 12x
Taxa mensal: 2%
Parcela regular (11x): R$ 94.56
Ultima parcela: R$ 94.54
Valor total: R$ 1134.70
Total de juros: R$ 134.70
```

> `--taxa` representa a taxa mensal em percentual (ex.: `2` para `2%` a.m. ou `1.5` para `1,5%` a.m.). Quando omitida, assume `0`.

## Como testar

A partir da raiz do repositorio:

```bash
./scripts/verify.sh
```

Ou diretamente com `unittest`:

```bash
python3 -m unittest discover -s apps/simulador-parcelas/tests -v
```
