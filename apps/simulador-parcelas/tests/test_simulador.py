"""Testes unitarios do simulador de parcelas mensais."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
import io
from pathlib import Path
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from simulador import (  # noqa: E402
    ResultadoSimulacao,
    calcular_parcela_mensal,
    main,
    simular_parcelamento,
)


class TestSimuladorParcelas(unittest.TestCase):
    def test_juros_zero_divisao_exata(self) -> None:
        resultado = simular_parcelamento(
            valor=1200,
            numero_parcelas=12,
            taxa_mensal_percentual=0,
        )
        self.assertEqual(
            resultado,
            ResultadoSimulacao(
                valor_principal=Decimal("1200.00"),
                numero_parcelas=12,
                taxa_mensal_percentual=Decimal("0"),
                valor_parcela=Decimal("100.00"),
                valor_total=Decimal("1200.00"),
                total_juros=Decimal("0.00"),
            ),
        )

    def test_juros_zero_com_arredondamento(self) -> None:
        resultado = simular_parcelamento(
            valor="100.00",
            numero_parcelas=3,
            taxa_mensal_percentual=0,
        )
        self.assertEqual(resultado.valor_parcela, Decimal("33.33"))
        self.assertEqual(resultado.valor_total, Decimal("100.00"))
        self.assertEqual(resultado.total_juros, Decimal("0.00"))

    def test_juros_zero_parcela_unica(self) -> None:
        parcela = calcular_parcela_mensal(valor=250.5, numero_parcelas=1)
        self.assertEqual(parcela, Decimal("250.50"))

    def test_juros_mensal_positivo_tabela_price(self) -> None:
        resultado = simular_parcelamento(
            valor=1000,
            numero_parcelas=12,
            taxa_mensal_percentual=2,
        )
        self.assertEqual(resultado.valor_principal, Decimal("1000.00"))
        self.assertEqual(resultado.valor_parcela, Decimal("94.56"))
        self.assertEqual(resultado.valor_total, Decimal("1134.72"))
        self.assertEqual(resultado.total_juros, Decimal("134.72"))

    def test_juros_mensal_positivo_parcela_unica(self) -> None:
        resultado = simular_parcelamento(
            valor=500,
            numero_parcelas=1,
            taxa_mensal_percentual=Decimal("1.5"),
        )
        self.assertEqual(resultado.valor_parcela, Decimal("507.50"))
        self.assertEqual(resultado.valor_total, Decimal("507.50"))
        self.assertEqual(resultado.total_juros, Decimal("7.50"))

    def test_juros_mensal_positivo_taxa_fracionaria_e_prazo_longo(self) -> None:
        parcela = calcular_parcela_mensal(
            valor="10000",
            numero_parcelas=24,
            taxa_mensal_percentual="1.25",
        )
        self.assertEqual(parcela, Decimal("484.87"))

    def test_entradas_invalidas_valor(self) -> None:
        valores_invalidos = [0, -1, -100.5, "0", "-10", "abc", "", float("nan"), float("inf"), True, None]
        for valor in valores_invalidos:
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError):
                    simular_parcelamento(valor=valor, numero_parcelas=6, taxa_mensal_percentual=1)

    def test_entradas_invalidas_numero_parcelas(self) -> None:
        parcelas_invalidas = [0, -1, -12, 1.5, "6", True, False, None]
        for numero_parcelas in parcelas_invalidas:
            with self.subTest(numero_parcelas=numero_parcelas):
                with self.assertRaises(ValueError):
                    simular_parcelamento(
                        valor=1000,
                        numero_parcelas=numero_parcelas,  # type: ignore[arg-type]
                        taxa_mensal_percentual=1,
                    )

    def test_entradas_invalidas_taxa_mensal(self) -> None:
        taxas_invalidas = [-0.01, -2, "-1.5", "abc", float("nan"), float("inf"), float("-inf"), False, None]
        for taxa in taxas_invalidas:
            with self.subTest(taxa=taxa):
                with self.assertRaises(ValueError):
                    simular_parcelamento(valor=1000, numero_parcelas=6, taxa_mensal_percentual=taxa)

    def test_cli_execucao_sucesso(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            codigo = main(["--valor", "1000", "--parcelas", "12", "--taxa", "2"])

        self.assertEqual(codigo, 0)
        self.assertEqual(stderr.getvalue(), "")
        saida = stdout.getvalue()
        self.assertIn("Valor da parcela: R$ 94.56", saida)
        self.assertIn("Valor total: R$ 1134.72", saida)
        self.assertIn("Total de juros: R$ 134.72", saida)

    def test_cli_execucao_erro_entrada_invalida(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            codigo = main(["--valor", "-100", "--parcelas", "6", "--taxa", "0"])

        self.assertEqual(codigo, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("Erro:", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
