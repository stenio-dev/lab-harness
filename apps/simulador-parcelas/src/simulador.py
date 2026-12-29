"""Simulador de parcelas mensais usando apenas a biblioteca padrao do Python."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP
import sys
from typing import Sequence

CENTAVO = Decimal("0.01")
ZERO = Decimal("0.00")
CEM = Decimal("100")

ValorNumerico = int | float | str | Decimal


@dataclass(frozen=True)
class ResultadoSimulacao:
    """Resumo calculado de um Plano de Parcelamento."""

    valor_principal: Decimal
    numero_parcelas: int
    taxa_mensal_percentual: Decimal
    valor_parcela: Decimal
    valor_ultima_parcela: Decimal
    valor_total: Decimal
    total_juros: Decimal

    @property
    def parcelas(self) -> tuple[Decimal, ...]:
        """Retorna todas as parcelas do plano, cuja soma fecha valor_total."""
        return (self.valor_parcela,) * (self.numero_parcelas - 1) + (
            self.valor_ultima_parcela,
        )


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


def _validar_principal(valor: ValorNumerico) -> Decimal:
    principal = _converter_decimal(valor, "valor")
    if principal <= 0:
        raise ValueError("valor deve ser maior que zero.")
    try:
        principal_centavos = principal.quantize(CENTAVO, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("valor excede a precisao suportada.") from exc
    if principal != principal_centavos:
        raise ValueError("valor deve ter no maximo 2 casas decimais.")
    return principal_centavos


def _validar_numero_parcelas(numero_parcelas: int) -> int:
    if isinstance(numero_parcelas, bool) or not isinstance(numero_parcelas, int):
        raise ValueError("numero_parcelas deve ser um inteiro positivo.")
    if numero_parcelas <= 0:
        raise ValueError("numero_parcelas deve ser maior que zero.")
    return numero_parcelas


def _simular_ultima_parcela_price(
    principal: Decimal,
    numero_parcelas: int,
    taxa_decimal: Decimal,
    valor_parcela: Decimal,
) -> Decimal | None:
    """Amortiza as n-1 primeiras parcelas e retorna a ultima, ou None se quitar antes."""
    saldo = principal
    for _ in range(numero_parcelas - 1):
        juros_mes = (saldo * taxa_decimal).quantize(CENTAVO, rounding=ROUND_HALF_UP)
        amortizacao = valor_parcela - juros_mes
        saldo -= amortizacao
        if saldo <= ZERO:
            return None

    juros_final = (saldo * taxa_decimal).quantize(CENTAVO, rounding=ROUND_HALF_UP)
    ultima_parcela = saldo + juros_final
    if ultima_parcela < CENTAVO:
        return None
    return ultima_parcela


def _calcular_price_com_fechamento(
    principal: Decimal,
    numero_parcelas: int,
    taxa_decimal: Decimal,
) -> tuple[Decimal, Decimal]:
    """Calcula (Parcela Regular, Ultima Parcela) pela Tabela Price com fechamento exato."""
    if numero_parcelas == 1:
        juros_mes = (principal * taxa_decimal).quantize(CENTAVO, rounding=ROUND_HALF_UP)
        ultima = principal + juros_mes
        return ultima, ultima

    fator = (Decimal("1") + taxa_decimal) ** numero_parcelas
    parcela_exata = principal * (taxa_decimal * fator) / (fator - Decimal("1"))
    parcela_inicial = max(
        CENTAVO,
        parcela_exata.quantize(CENTAVO, rounding=ROUND_HALF_UP),
    )

    ultima = _simular_ultima_parcela_price(
        principal=principal,
        numero_parcelas=numero_parcelas,
        taxa_decimal=taxa_decimal,
        valor_parcela=parcela_inicial,
    )
    if ultima is not None:
        return parcela_inicial, ultima

    # Recuo em centavos (busca binaria pelo maior valor valido em [0.01, parcela_inicial - 0.01])
    baixo = 1
    alto = int((parcela_inicial / CENTAVO).to_integral_value()) - 1
    melhor_parcela = CENTAVO
    melhor_ultima = _simular_ultima_parcela_price(
        principal=principal,
        numero_parcelas=numero_parcelas,
        taxa_decimal=taxa_decimal,
        valor_parcela=CENTAVO,
    )
    assert melhor_ultima is not None

    while baixo <= alto:
        meio = (baixo + alto) // 2
        candidata = CENTAVO * meio
        ultima_candidata = _simular_ultima_parcela_price(
            principal=principal,
            numero_parcelas=numero_parcelas,
            taxa_decimal=taxa_decimal,
            valor_parcela=candidata,
        )
        if ultima_candidata is not None:
            melhor_parcela = candidata
            melhor_ultima = ultima_candidata
            baixo = meio + 1
        else:
            alto = meio - 1

    return melhor_parcela, melhor_ultima


def simular_parcelamento(
    valor: ValorNumerico,
    numero_parcelas: int,
    taxa_mensal_percentual: ValorNumerico = 0,
) -> ResultadoSimulacao:
    """Calcula um Plano de Parcelamento com fechamento contabil na ultima parcela.

    Args:
        valor: Principal financiado, estritamente em centavos (>= R$ 0.01).
        numero_parcelas: Quantidade de parcelas mensais (inteiro > 0), com
            valor >= numero_parcelas * R$ 0.01.
        taxa_mensal_percentual: Taxa mensal em percentual (ex.: 2.5 para 2,5% a.m.).
            Aceita 0 para parcelamento sem juros.

    Returns:
        ResultadoSimulacao com fechamento exato em centavos (soma das parcelas == valor_total).

    Raises:
        ValueError: Se qualquer parametro violar as regras de dominio.
    """
    principal = _validar_principal(valor)
    parcelas = _validar_numero_parcelas(numero_parcelas)

    if principal < CENTAVO * parcelas:
        raise ValueError(
            "valor deve ser suficiente para ao menos R$ 0.01 por parcela."
        )

    taxa_percentual = _converter_decimal(
        taxa_mensal_percentual, "taxa_mensal_percentual"
    )
    if taxa_percentual < 0:
        raise ValueError("taxa_mensal_percentual nao pode ser negativa.")

    if taxa_percentual == 0:
        valor_parcela = (principal / Decimal(parcelas)).quantize(
            CENTAVO, rounding=ROUND_DOWN
        )
        valor_ultima_parcela = principal - valor_parcela * (parcelas - 1)
        if parcelas == 1:
            valor_parcela = valor_ultima_parcela
        valor_total = principal
        total_juros = ZERO
    else:
        taxa_decimal = taxa_percentual / CEM
        valor_parcela, valor_ultima_parcela = _calcular_price_com_fechamento(
            principal=principal,
            numero_parcelas=parcelas,
            taxa_decimal=taxa_decimal,
        )
        valor_total = valor_parcela * (parcelas - 1) + valor_ultima_parcela
        total_juros = valor_total - principal

    return ResultadoSimulacao(
        valor_principal=principal,
        numero_parcelas=parcelas,
        taxa_mensal_percentual=taxa_percentual,
        valor_parcela=valor_parcela,
        valor_ultima_parcela=valor_ultima_parcela,
        valor_total=valor_total,
        total_juros=total_juros,
    )


def calcular_parcela_mensal(
    valor: ValorNumerico,
    numero_parcelas: int,
    taxa_mensal_percentual: ValorNumerico = 0,
) -> Decimal:
    """Retorna o valor da Parcela Regular arredondado em centavos.

    A Ultima Parcela do Plano de Parcelamento pode diferir para fechamento contabil
    em centavos; use simular_parcelamento() para obter o plano completo.
    """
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
        help="Principal financiado em centavos (ex.: 1000.00).",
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
        help="Taxa mensal em %% (ex.: 0 ou 2.5). Padrao: 0.",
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
    if resultado.valor_parcela == resultado.valor_ultima_parcela:
        print(f"Valor da parcela: R$ {resultado.valor_parcela:.2f}")
    else:
        print(
            f"Parcela regular ({resultado.numero_parcelas - 1}x): "
            f"R$ {resultado.valor_parcela:.2f}"
        )
        print(f"Ultima parcela: R$ {resultado.valor_ultima_parcela:.2f}")
    print(f"Valor total: R$ {resultado.valor_total:.2f}")
    print(f"Total de juros: R$ {resultado.total_juros:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
