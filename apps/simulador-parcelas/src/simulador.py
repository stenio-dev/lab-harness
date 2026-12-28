"""Simulador de parcelas mensais usando apenas a biblioteca padrao do Python."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import sys
from typing import Sequence

CENTAVO = Decimal("0.01")
CEM = Decimal("100")

ValorNumerico = int | float | str | Decimal


@dataclass(frozen=True)
class ResultadoSimulacao:
    """Resumo calculado de uma simulacao de parcelamento."""

    valor_principal: Decimal
    numero_parcelas: int
    taxa_mensal_percentual: Decimal
    valor_parcela: Decimal
    valor_total: Decimal
    total_juros: Decimal


def _converter_decimal(valor: ValorNumerico, nome_campo: str) -> Decimal:
    if isinstance(valor, bool):
        raise ValueError(f"{nome_campo} deve ser um numero valido.")
    if isinstance(valor, Decimal):
        numero = valor
    elif isinstance(valor, (int, float, str)):
        try:
            numero = Decimal(str(valor).strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"{nome_campo} deve ser um numero valido.") from exc
    else:
        raise ValueError(f"{nome_campo} deve ser um numero valido.")

    if not numero.is_finite():
        raise ValueError(f"{nome_campo} deve ser um numero finito.")
    return numero


def _validar_numero_parcelas(numero_parcelas: int) -> int:
    if isinstance(numero_parcelas, bool) or not isinstance(numero_parcelas, int):
        raise ValueError("numero_parcelas deve ser um inteiro positivo.")
    if numero_parcelas <= 0:
        raise ValueError("numero_parcelas deve ser maior que zero.")
    return numero_parcelas


def simular_parcelamento(
    valor: ValorNumerico,
    numero_parcelas: int,
    taxa_mensal_percentual: ValorNumerico = 0,
) -> ResultadoSimulacao:
    """Calcula a parcela mensal, valor total e juros de um parcelamento.

    Args:
        valor: Valor principal financiado (deve ser > 0).
        numero_parcelas: Quantidade de parcelas mensais (inteiro > 0).
        taxa_mensal_percentual: Taxa de juros mensal em percentual (ex.: 2.5 para 2,5% a.m.).
            Aceita 0 para parcelamento sem juros.

    Returns:
        ResultadoSimulacao com os valores arredondados para 2 casas decimais.

    Raises:
        ValueError: Se qualquer parametro for invalido.
    """
    principal = _converter_decimal(valor, "valor")
    if principal <= 0:
        raise ValueError("valor deve ser maior que zero.")

    parcelas = _validar_numero_parcelas(numero_parcelas)

    taxa_percentual = _converter_decimal(
        taxa_mensal_percentual, "taxa_mensal_percentual"
    )
    if taxa_percentual < 0:
        raise ValueError("taxa_mensal_percentual nao pode ser negativa.")

    principal_arredondado = principal.quantize(CENTAVO, rounding=ROUND_HALF_UP)

    if taxa_percentual == 0:
        valor_parcela = (principal / Decimal(parcelas)).quantize(
            CENTAVO, rounding=ROUND_HALF_UP
        )
        valor_total = principal_arredondado
        total_juros = Decimal("0.00")
    else:
        taxa_decimal = taxa_percentual / CEM
        fator = (Decimal("1") + taxa_decimal) ** parcelas
        parcela_exata = principal * (taxa_decimal * fator) / (fator - Decimal("1"))
        valor_parcela = parcela_exata.quantize(CENTAVO, rounding=ROUND_HALF_UP)
        valor_total = (valor_parcela * parcelas).quantize(
            CENTAVO, rounding=ROUND_HALF_UP
        )
        total_juros = max(
            Decimal("0.00"),
            (valor_total - principal_arredondado).quantize(
                CENTAVO, rounding=ROUND_HALF_UP
            ),
        )

    return ResultadoSimulacao(
        valor_principal=principal_arredondado,
        numero_parcelas=parcelas,
        taxa_mensal_percentual=taxa_percentual,
        valor_parcela=valor_parcela,
        valor_total=valor_total,
        total_juros=total_juros,
    )


def calcular_parcela_mensal(
    valor: ValorNumerico,
    numero_parcelas: int,
    taxa_mensal_percentual: ValorNumerico = 0,
) -> Decimal:
    """Retorna apenas o valor da parcela mensal arredondado em centavos."""
    return simular_parcelamento(
        valor=valor,
        numero_parcelas=numero_parcelas,
        taxa_mensal_percentual=taxa_mensal_percentual,
    ).valor_parcela


def _criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Simulador de parcelas mensais (juros 0% ou Tabela Price)."
    )
    parser.add_argument(
        "--valor",
        required=True,
        help="Valor principal financiado (ex.: 1000.00).",
    )
    parser.add_argument(
        "--parcelas",
        required=True,
        type=int,
        help="Numero de parcelas mensais (inteiro > 0).",
    )
    parser.add_argument(
        "--taxa",
        default="0",
        help="Taxa de juros mensal em %% (ex.: 0 ou 2.5). Padrao: 0.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _criar_parser()
    args = parser.parse_args(argv)

    try:
        resultado = simular_parcelamento(
            valor=args.valor,
            numero_parcelas=args.parcelas,
            taxa_mensal_percentual=args.taxa,
        )
    except ValueError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    print(f"Valor principal: R$ {resultado.valor_principal:.2f}")
    print(f"Parcelas: {resultado.numero_parcelas}x")
    print(f"Taxa mensal: {resultado.taxa_mensal_percentual}%")
    print(f"Valor da parcela: R$ {resultado.valor_parcela:.2f}")
    print(f"Valor total: R$ {resultado.valor_total:.2f}")
    print(f"Total de juros: R$ {resultado.total_juros:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
