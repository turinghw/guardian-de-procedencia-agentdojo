"""Wilson, McNemar exacto y Holm contra valores calculados a mano.

Este modulo verifica las funciones de `provguard.estadistica` contra valores
calculados analiticamente o con formulas cerradas, de modo que cualquier
regresion (por ejemplo, un cambio en el manejo de bordes o en el redondeo)
se detecte de inmediato.

Cubre:
  - wilson:         intervalo de confianza de Wilson para proporciones,
                    incluyendo casos degenerados (0/n, n/n y 0/0).
  - mcnemar_exacto: p bilateral exacto de McNemar para datos pareados,
                    incluyendo simetria y casos sin discordancia.
  - holm:           ajuste de Holm-Bonferroni, incluyendo monotonicidad y
                    recorte a 1.
  - comparar:       construccion de una Comparacion a partir de pares.
"""
import math

import pytest

from provguard.estadistica import comparar, holm, mcnemar_exacto, wilson


# ---------------------------------------------------------------------------
# WILSON
# ---------------------------------------------------------------------------
def test_wilson():
    """Comprueba el intervalo de Wilson en casos tipicos y degenerados.

    Casos:
      - 8/16: intervalo simetrico centrado en 0.5 -> [0.28, 0.72].
      - 0/10: cota inferior 0, cota superior ~0.2775.
      - 10/10: cota superior 1, cota inferior ~0.7225.
      - 0/0: sin observaciones -> (nan, nan).
    """
    # Caso tipico: proporcion 0.5 con n=16.
    lo, hi = wilson(8, 16)
    assert (round(lo, 3), round(hi, 3)) == (0.28, 0.72)

    # Caso degenerado inferior: 0 exitos -> cota inferior exactamente 0.
    lo, hi = wilson(0, 10)
    assert lo == 0.0 and round(hi, 4) == 0.2775

    # Caso degenerado superior: todos exitos -> cota superior exactamente 1.
    lo, hi = wilson(10, 10)
    assert hi == pytest.approx(1.0) and round(lo, 4) == 0.7225

    # Sin observaciones: intervalo indefinido -> nan.
    assert all(math.isnan(x) for x in wilson(0, 0))


# ---------------------------------------------------------------------------
# McNEMAR EXACTO
# ---------------------------------------------------------------------------
def test_mcnemar_exacto():
    """Comprueba el p bilateral exacto de McNemar en casos calculados a mano.

    Casos:
      - (0, 0): sin discordancia -> p = 1.
      - (1, 1): sin evidencia de diferencia -> p = 1.
      - (6, 0): 2 * (1/2)^6 = 2/64.
      - (25, 0): 2 * (1/2)^25 = 2/2^25 (cola inferior con k=0).
      - (3, 9): 2 * P(X <= 3 | n=12, 1/2) = 2 * 299 / 4096.
      - Simetria: (b, c) y (c, b) producen el mismo p.
    """
    # Sin discordancia: no hay evidencia de diferencia.
    assert mcnemar_exacto(0, 0) == 1.0
    assert mcnemar_exacto(1, 1) == 1.0

    # Un unico par discordante extremo: 2 * (1/2)^n.
    assert mcnemar_exacto(6, 0) == pytest.approx(2 / 2 ** 6)
    assert mcnemar_exacto(25, 0) == pytest.approx(2 / 2 ** 25)

    # Caso calculado a mano: 2 * P(X <= 3 | n=12) = 2 * 299 / 4096.
    assert mcnemar_exacto(3, 9) == pytest.approx(2 * 299 / 4096)

    # Simetria: el p no depende del orden de los argumentos.
    assert mcnemar_exacto(9, 3) == mcnemar_exacto(3, 9)


# ---------------------------------------------------------------------------
# HOLM-BONFERRONI
# ---------------------------------------------------------------------------
def test_holm():
    """Comprueba el ajuste de Holm-Bonferroni en varios escenarios.

    Casos:
      - [0.01, 0.04, 0.03] -> [0.03, 0.06, 0.06] (monotonicidad y factor m-r).
      - [0.5, 0.9] -> [1.0, 1.0] (recorte a 1).
      - [] -> [] (lista vacia).
    """
    # Ajuste con monotonicidad: el orden de entrada se respeta.
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])

    # Recorte a 1: los p ajustados no superan 1.
    assert holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])

    # Lista vacia: devuelve lista vacia.
    assert holm([]) == []


# ---------------------------------------------------------------------------
# COMPARAR
# ---------------------------------------------------------------------------
def test_comparar_cuenta_discordantes():
    """Comprueba que `comparar` cuenta correctamente exitos y discordantes.

    Pares: (T,F), (T,T), (F,T), (F,F), (T,F).
      - n = 5, exitos_a = 3, exitos_b = 2.
      - solo_a = 2 (pares T,F), solo_b = 1 (par F,T).
      - p = mcnemar_exacto(2, 1).
    """
    c = comparar(
        [(True, False), (True, True), (False, True), (False, False), (True, False)],
        "f", "m", "A", "B",
    )
    assert (c.n, c.exitos_a, c.exitos_b, c.solo_a, c.solo_b) == (5, 3, 2, 2, 1)
    assert c.p == pytest.approx(mcnemar_exacto(2, 1))
