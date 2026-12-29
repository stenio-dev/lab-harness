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
    def assertInvariantesContabeis(self, resultado: ResultadoSimulacao) -> None:
        self.assertEqual(len(resultado.parcelas), resultado.numero_parcelas)
        self.assertEqual(sum(resultado.parcelas), resultado.valor_total)
        self.assertEqual(
            resultado.total_juros,
            resultado.valor_total - resultado.valor_principal,
        )
        self.assertGreaterEqual(resultado.total_juros, Decimal("0.00"))
        self.assertEqual(resultado.parcelas[-1], resultado.valor_ultima_parcela)
        for parcela in resultado.parcelas:
            self.assertGreaterEqual(parcela, Decimal("0.01"))
        if resultado.taxa_mensal_percentual == 0:
            self.assertEqual(resultado.valor_total, resultado.valor_principal)
            self.assertEqual(resultado.total_juros, Decimal("0.00"))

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
                valor_ultima_parcela=Decimal("100.00"),
                valor_total=Decimal("1200.00"),
                total_juros=Decimal("0.00"),
            ),
        )
        self.assertInvariantesContabeis(resultado)

    def test_juros_zero_com_fechamento_na_ultima_parcela_3x(self) -> None:
        resultado = simular_parcelamento(
            valor="100.00",
            numero_parcelas=3,
            taxa_mensal_percentual=0,
        )
        self.assertEqual(resultado.valor_parcela, Decimal("33.33"))
        self.assertEqual(resultado.valor_ultima_parcela, Decimal("33.34"))
        self.assertEqual(
            resultado.parcelas,
            (Decimal("33.33"), Decimal("33.33"), Decimal("33.34")),
        )
        self.assertEqual(resultado.valor_total, Decimal("100.00"))
        self.assertEqual(resultado.total_juros, Decimal("0.00"))
        self.assertInvariantesContabeis(resultado)

    def test_juros_zero_com_fechamento_na_ultima_parcela_6x(self) -> None:
        resultado = simular_parcelamento(
            valor="100.00",
            numero_parcelas=6,
            taxa_mensal_percentual=0,
        )
        self.assertEqual(resultado.valor_parcela, Decimal("16.66"))
        self.assertEqual(resultado.valor_ultima_parcela, Decimal("16.70"))
        self.assertEqual(resultado.valor_total, Decimal("100.00"))
        self.assertEqual(resultado.total_juros, Decimal("0.00"))
        self.assertInvariantesContabeis(resultado)

    def test_juros_zero_parcela_unica(self) -> None:
        resultado = simular_parcelamento(valor=250.5, numero_parcelas=1)
        self.assertEqual(resultado.valor_parcela, Decimal("250.50"))
        self.assertEqual(resultado.valor_ultima_parcela, Decimal("250.50"))
        self.assertEqual(resultado.parcelas, (Decimal("250.50"),))
        self.assertEqual(calcular_parcela_mensal(valor=250.5, numero_parcelas=1), Decimal("250.50"))
        self.assertInvariantesContabeis(resultado)

    def test_juros_zero_principal_minimo_por_parcela(self) -> None:
        resultado = simular_parcelamento(valor="0.03", numero_parcelas=3, taxa_mensal_percentual=0)
        self.assertEqual(resultado.parcelas, (Decimal("0.01"), Decimal("0.01"), Decimal("0.01")))
        self.assertInvariantesContabeis(resultado)

    def test_juros_mensal_positivo_tabela_price_com_fechamento(self) -> None:
        resultado = simular_parcelamento(
            valor=1000,
            numero_parcelas=12,
            taxa_mensal_percentual=2,
        )
        self.assertEqual(resultado.valor_principal, Decimal("1000.00"))
        self.assertEqual(resultado.valor_parcela, Decimal("94.56"))
        self.assertEqual(resultado.valor_ultima_parcela, Decimal("94.54"))
        self.assertEqual(resultado.valor_total, Decimal("1134.70"))
        self.assertEqual(resultado.total_juros, Decimal("134.70"))
        self.assertInvariantesContabeis(resultado)

    def test_juros_mensal_positivo_parcela_unica(self) -> None:
        resultado = simular_parcelamento(
            valor=500,
            numero_parcelas=1,
            taxa_mensal_percentual=Decimal("1.5"),
        )
        self.assertEqual(resultado.valor_parcela, Decimal("507.50"))
        self.assertEqual(resultado.valor_ultima_parcela, Decimal("507.50"))
        self.assertEqual(resultado.valor_total, Decimal("507.50"))
        self.assertEqual(resultado.total_juros, Decimal("7.50"))
        self.assertInvariantesContabeis(resultado)

    def test_juros_mensal_positivo_taxa_fracionaria_e_prazo_longo(self) -> None:
        resultado = simular_parcelamento(
            valor="10000",
            numero_parcelas=24,
            taxa_mensal_percentual="1.25",
        )
        self.assertEqual(resultado.valor_parcela, Decimal("484.87"))
        self.assertEqual(resultado.valor_ultima_parcela, Decimal("484.81"))
        self.assertEqual(resultado.valor_total, Decimal("11636.82"))
        self.assertEqual(resultado.total_juros, Decimal("1636.82"))
        self.assertEqual(
            calcular_parcela_mensal(
                valor="10000",
                numero_parcelas=24,
                taxa_mensal_percentual="1.25",
            ),
            Decimal("484.87"),
        )
        self.assertInvariantesContabeis(resultado)

    def test_juros_mensal_positivo_taxa_muito_pequena_nao_fica_abaixo_do_principal(self) -> None:
        resultado = simular_parcelamento(
            valor="100.00",
            numero_parcelas=3,
            taxa_mensal_percentual="0.001",
        )
        self.assertEqual(resultado.valor_parcela, Decimal("33.33"))
        self.assertEqual(resultado.valor_ultima_parcela, Decimal("33.34"))
        self.assertEqual(resultado.valor_total, Decimal("100.00"))
        self.assertEqual(resultado.total_juros, Decimal("0.00"))
        self.assertInvariantesContabeis(resultado)

    def test_juros_mensal_positivo_guarda_contra_quitacao_antecipada(self) -> None:
        cenarios = [
            ("100.00", 240, "2"),
            ("1.00", 60, "2"),
            ("10.00", 360, "0.05"),
            ("50.00", 360, "0.01"),
        ]
        for valor, parcelas, taxa in cenarios:
            with self.subTest(valor=valor, parcelas=parcelas, taxa=taxa):
                resultado = simular_parcelamento(
                    valor=valor,
                    numero_parcelas=parcelas,
                    taxa_mensal_percentual=taxa,
                )
                self.assertInvariantesContabeis(resultado)

    def test_principal_com_zeros_a_direita_em_centavos_e_aceito(self) -> None:
        resultado = simular_parcelamento(valor="100.000", numero_parcelas=2, taxa_mensal_percentual=0)
        self.assertEqual(resultado.valor_principal, Decimal("100.00"))
        self.assertEqual(resultado.valor_parcela, Decimal("50.00"))
        self.assertEqual(resultado.valor_ultima_parcela, Decimal("50.00"))

    def test_entradas_invalidas_valor(self) -> None:
        valores_invalidos = [
            0,
            -1,
            -100.5,
            "0",
            "-10",
            "0.004",
            "100.005",
            "100.001",
            100.123,
            "abc",
            "",
            float("nan"),
            float("inf"),
            True,
            None,
        ]
        for valor in valores_invalidos:
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError):
                    simular_parcelamento(valor=valor, numero_parcelas=6, taxa_mensal_percentual=1)

    def test_entradas_invalidas_principal_menor_que_um_centavo_por_parcela(self) -> None:
        for valor, parcelas in [("0.05", 7), ("0.01", 2), ("1.00", 101)]:
            with self.subTest(valor=valor, parcelas=parcelas):
                with self.assertRaises(ValueError):
                    simular_parcelamento(
                        valor=valor,
                        numero_parcelas=parcelas,
                        taxa_mensal_percentual=0,
                    )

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

    def test_cli_execucao_sucesso_com_ajuste_na_ultima_parcela_juros_positivo(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            codigo = main(["--valor", "1000", "--parcelas", "12", "--taxa", "2"])

        self.assertEqual(codigo, 0)
        self.assertEqual(stderr.getvalue(), "")
        saida = stdout.getvalue()
        self.assertIn("Parcela regular (11x): R$ 94.56", saida)
        self.assertIn("Ultima parcela: R$ 94.54", saida)
        self.assertNotIn("Valor da parcela:", saida)
        self.assertIn("Valor total: R$ 1134.70", saida)
        self.assertIn("Total de juros: R$ 134.70", saida)

    def test_cli_execucao_sucesso_com_ajuste_na_ultima_parcela_juros_zero(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            codigo = main(["--valor", "100", "--parcelas", "3", "--taxa", "0"])

        self.assertEqual(codigo, 0)
        self.assertEqual(stderr.getvalue(), "")
        saida = stdout.getvalue()
        self.assertIn("Parcela regular (2x): R$ 33.33", saida)
        self.assertIn("Ultima parcela: R$ 33.34", saida)
        self.assertIn("Valor total: R$ 100.00", saida)
        self.assertIn("Total de juros: R$ 0.00", saida)

    def test_cli_execucao_sucesso_parcelas_iguais_linha_unica(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            codigo = main(["--valor", "1200", "--parcelas", "12", "--taxa", "0"])

        self.assertEqual(codigo, 0)
        self.assertEqual(stderr.getvalue(), "")
        saida = stdout.getvalue()
        self.assertIn("Valor da parcela: R$ 100.00", saida)
        self.assertNotIn("Parcela regular", saida)
        self.assertNotIn("Ultima parcela:", saida)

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
