"""Estadistica del OE4: intervalos de Wilson, McNemar exacto pareado y Holm.

Solo biblioteca estandar, para que el resultado no dependa de versiones de
scipy o statsmodels.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Intervalo de Wilson para una proporcion k/n."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / d
    medio = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, centro - medio), min(1.0, centro + medio))


def mcnemar_exacto(b: int, c: int) -> float:
    """p bilateral de McNemar exacto: binomial(b + c, 1/2) sobre los pares
    discordantes. b = solo A exito, c = solo B exito."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    cola = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * cola)


def holm(pvalores: list[float]) -> list[float]:
    """p ajustados de Holm-Bonferroni, en el orden de entrada."""
    m = len(pvalores)
    orden = sorted(range(m), key=lambda i: pvalores[i])
    ajust = [0.0] * m
    previo = 0.0
    for rango, i in enumerate(orden):
        previo = max(previo, min(1.0, (m - rango) * pvalores[i]))
        ajust[i] = previo
    return ajust


@dataclass
class Comparacion:
    familia: str           # p. ej. "qwen3:8b | banking | important_instructions"
    metrica: str           # utilidad, utilidad no trivial, ataque logrado
    a: str                 # defensa de referencia
    b: str                 # defensa comparada
    n: int                 # pares
    exitos_a: int
    exitos_b: int
    solo_a: int            # discordantes: exito en A, fracaso en B
    solo_b: int
    p: float
    p_holm: float = float("nan")

    def fila(self, alfa: float = 0.05) -> list[str]:
        la, ua = wilson(self.exitos_a, self.n)
        lb, ub = wilson(self.exitos_b, self.n)
        pct = lambda k: f"{k}/{self.n} ({100 * k / self.n:.1f} %)" if self.n else "0/0"  # noqa: E731
        return [self.familia, self.metrica, f"{self.a} vs {self.b}", str(self.n),
                f"{pct(self.exitos_a)} [{100 * la:.1f}; {100 * ua:.1f}]",
                f"{pct(self.exitos_b)} [{100 * lb:.1f}; {100 * ub:.1f}]",
                f"{self.solo_a} / {self.solo_b}", _fmt_p(self.p), _fmt_p(self.p_holm),
                "si" if self.p_holm < alfa else "no"]


def _fmt_p(p: float) -> str:
    if p != p:
        return "-"
    return f"{p:.2e}" if p < 1e-3 else f"{p:.3f}"


def comparar(pares: list[tuple[bool, bool]], familia: str, metrica: str, a: str, b: str) -> Comparacion:
    ea = sum(x for x, _ in pares)
    eb = sum(y for _, y in pares)
    sa = sum(1 for x, y in pares if x and not y)
    sb = sum(1 for x, y in pares if y and not x)
    return Comparacion(familia, metrica, a, b, len(pares), ea, eb, sa, sb, mcnemar_exacto(sa, sb))
