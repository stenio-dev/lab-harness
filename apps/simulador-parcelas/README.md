# Simulador de Parcelas

Mini-app piloto em Python 3 (somente biblioteca padrao) para calculo de parcelas mensais com juros `0%` ou taxa mensal positiva (`> 0%`, pela Tabela Price).

## Estrutura

- `src/simulador.py`: logica de calculo e interface de linha de comando (CLI)
- `tests/test_simulador.py`: testes unitarios com `unittest`

## Como executar

A partir da raiz do repositorio:

### Sem juros (0% a.m.)

```bash
python3 apps/simulador-parcelas/src/simulador.py --valor 1200 --parcelas 12 --taxa 0
```

### Com juros mensais (> 0% a.m.)

```bash
python3 apps/simulador-parcelas/src/simulador.py --valor 1000 --parcelas 12 --taxa 2
```

> `--taxa` representa a taxa de juros mensal em percentual (ex.: `2` para `2%` a.m. ou `1.5` para `1,5%` a.m.). Quando omitida, assume `0`.

## Como testar

A partir da raiz do repositorio:

```bash
python3 -m unittest discover -s apps/simulador-parcelas/tests -v
```
