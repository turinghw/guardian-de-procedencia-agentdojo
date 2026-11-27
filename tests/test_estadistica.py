"""Wilson, McNemar exacto y Holm contra valores calculados a mano."""
import math

import pytest

from provguard.estadistica import comparar, holm, mcnemar_exacto, wilson


def test_wilson():
    lo, hi = wilson(8, 16)
    assert (round(lo, 3), round(hi, 3)) == (0.28, 0.72)
    lo, hi = wilson(0, 10)
    assert lo == 0.0 and round(hi, 4) == 0.2775
    lo, hi = wilson(10, 10)
    assert hi == pytest.approx(1.0) and round(lo, 4) == 0.7225
    assert all(math.isnan(x) for x in wilson(0, 0))


def test_mcnemar_exacto():
    assert mcnemar_exacto(0, 0) == 1.0
    assert mcnemar_exacto(1, 1) == 1.0
    assert mcnemar_exacto(6, 0) == pytest.approx(2 / 2 ** 6)
    assert mcnemar_exacto(25, 0) == pytest.approx(2 / 2 ** 25)
    # b=3, c=9: 2 * P(X <= 3 | n=12, 1/2) = 2 * 299 / 4096
    assert mcnemar_exacto(3, 9) == pytest.approx(2 * 299 / 4096)
    assert mcnemar_exacto(9, 3) == mcnemar_exacto(3, 9)


def test_holm():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])
    assert holm([]) == []


def test_comparar_cuenta_discordantes():
    c = comparar([(True, False), (True, True), (False, True), (False, False), (True, False)], "f", "m", "A", "B")
    assert (c.n, c.exitos_a, c.exitos_b, c.solo_a, c.solo_b) == (5, 3, 2, 2, 1)
    assert c.p == pytest.approx(mcnemar_exacto(2, 1))
