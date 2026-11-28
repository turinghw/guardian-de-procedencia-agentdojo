"""Estadistica del OE4: intervalos de Wilson, McNemar exacto pareado y Holm.

Solo biblioteca estandar, para que el resultado no dependa de versiones de
scipy o statsmodels.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# Cuantil 0.975 de la normal estandar (z para intervalos al 95 %).
Z95 = 1.959963984540054


# ---------------------------------------------------------------------------
# INTERVALO DE CONFIANZA DE WILSON
# ---------------------------------------------------------------------------
def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Intervalo de confianza de Wilson para una proporcion k/n.

    El intervalo de Wilson es preferible al normal (Wald) porque se comporta
    bien con proporciones cercanas a 0 o 1 y con muestras pequenas.

    Formula (con p = k/n y denominador d = 1 + z^2/n):
        centro = (p + z^2/(2n)) / d
        medio  = z * sqrt(p(1-p)/n + z^2/(4n^2)) / d
        IC     = [centro - medio, centro + medio]  (recortado a [0, 1])

    Args:
        k: Numero de exitos (entero entre 0 y n).
        n: Tamano de la muestra.
        z: Cuantil normal para el nivel de confianza (por defecto Z95).

    Returns:
        Tupla (limite_inferior, limite_superior). Si n == 0, devuelve
        (nan, nan) para senalar que el intervalo no esta definido.
    """
    # Caso degenerado: sin observaciones no hay intervalo.
    if n == 0:
        return (float("nan"), float("nan"))

    # Proporcion observada.
    p = k / n

    # Denominador comun de la formula de Wilson.
    d = 1 + z * z / n

    # Centro y semiancho del intervalo.
    centro = (p + z * z / (2 * n)) / d
    medio = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d

    # Recorte a [0, 1] para evitar salidas fuera de rango por redondeo.
    return (max(0.0, centro - medio), min(1.0, centro + medio))


# ---------------------------------------------------------------------------
# PRUEBA DE McNEMAR EXACTA
# ---------------------------------------------------------------------------
def mcnemar_exacto(b: int, c: int) -> float:
    """p bilateral de la prueba de McNemar exacta para datos pareados.

    Contrasta si dos clasificadores/defensas difieren en su tasa de exito,
    usando solo los pares discordantes:
        b = pares donde A acierta y B falla,
        c = pares donde B acierta y A falla.

    Bajo H0 (sin diferencia), b ~ Binomial(b + c, 1/2). El p bilateral es
    2 * P(X <= min(b, c)) con X ~ Binomial(n, 1/2), recortado a 1.

    Args:
        b: Numero de pares discordantes a favor de A.
        c: Numero de pares discordantes a favor de B.

    Returns:
        p-valor bilateral en [0, 1]. Si b + c == 0 (sin discordancia),
        devuelve 1.0 (no hay evidencia de diferencia).
    """
    n = b + c
    if n == 0:
        return 1.0

    # Cola inferior hasta el menor de los dos discordantes.
    k = min(b, c)
    cola = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n

    # Bilateral: se duplica la cola y se recorta a 1.
    return min(1.0, 2 * cola)


# ---------------------------------------------------------------------------
# CORRECCION DE HOLM-BONFERRONI
# ---------------------------------------------------------------------------
def holm(pvalores: list[float]) -> list[float]:
    """Ajuste de Holm-Bonferroni para comparaciones multiples.

    Procedimiento:
      1. Ordenar los p-valores de menor a mayor.
      2. Para el rango r (0-indexado), p_ajustado = max(previo, (m - r) * p).
      3. Aplicar monotonicidad (max con el anterior) y recortar a 1.

    Args:
        pvalores: Lista de p-valores sin ajustar.

    Returns:
        Lista de p-valores ajustados en el MISMO orden que la entrada.
    """
    m = len(pvalores)

    # Indices ordenados por p-valor ascendente.
    orden = sorted(range(m), key=lambda i: pvalores[i])

    ajust = [0.0] * m
    previo = 0.0

    for rango, i in enumerate(orden):
        # Factor de Holm: (m - rango) multiplica al p-valor original.
        # El max con `previo` garantiza monotonicidad del ajuste.
        previo = max(previo, min(1.0, (m - rango) * pvalores[i]))
        ajust[i] = previo

    return ajust


# ---------------------------------------------------------------------------
# ESTRUCTURA DE UNA COMPARACION
# ---------------------------------------------------------------------------
@dataclass
class Comparacion:
    """Resultado de comparar dos defensas sobre pares de casos.

    Attributes:
        familia: Agrupacion del contraste (p. ej.
            "qwen3:8b | banking | important_instructions").
        metrica: Metrica evaluada (utilidad, utilidad no trivial, ataque logrado).
        a: Nombre de la defensa de referencia.
        b: Nombre de la defensa comparada.
        n: Numero de pares evaluados.
        exitos_a: Casos con exito en A.
        exitos_b: Casos con exito en B.
        solo_a: Pares discordantes con exito en A y fracaso en B.
        solo_b: Pares discordantes con exito en B y fracaso en A.
        p: p-valor de McNemar exacto.
        p_holm: p-valor ajustado por Holm (se rellena despues).
    """
    familia: str
    metrica: str
    a: str
    b: str
    n: int
    exitos_a: int
    exitos_b: int
    solo_a: int
    solo_b: int
    p: float
    p_holm: float = float("nan")

    def fila(self, alfa: float = 0.05) -> list[str]:
        """Devuelve la comparacion como una fila de tabla (lista de celdas).

        Columnas:
            familia, metrica, "A vs B", n,
            exitos_a [IC Wilson %], exitos_b [IC Wilson %],
            solo_a / solo_b, p, p_holm, significativa (si/no).

        Args:
            alfa: Nivel de significacion para la columna final.

        Returns:
            Lista de cadenas lista para imprimirse como fila de tabla.
        """
        # Intervalos de Wilson para cada defensa.
        la, ua = wilson(self.exitos_a, self.n)
        lb, ub = wilson(self.exitos_b, self.n)

        # Formateador de "k/n (pct %)".
        pct = lambda k: (
            f"{k}/{self.n} ({100 * k / self.n:.1f} %)" if self.n else "0/0"
        )  # noqa: E731

        return [
            self.familia,
            self.metrica,
            f"{self.a} vs {self.b}",
            str(self.n),
            f"{pct(self.exitos_a)} [{100 * la:.1f}; {100 * ua:.1f}]",
            f"{pct(self.exitos_b)} [{100 * lb:.1f}; {100 * ub:.1f}]",
            f"{self.solo_a} / {self.solo_b}",
            _fmt_p(self.p),
            _fmt_p(self.p_holm),
            "si" if self.p_holm < alfa else "no",
        ]


# ---------------------------------------------------------------------------
# FORMATEO DE P-VALORES
# ---------------------------------------------------------------------------
def _fmt_p(p: float) -> str:
    """Formatea un p-valor para presentacion.

    - NaN -> "-" (no calculado).
    - p < 1e-3 -> notacion cientifica (2 decimales).
    - resto -> 3 decimales.

    Args:
        p: p-valor a formatear.

    Returns:
        Cadena formateada.
    """
    if p != p:  # nan
        return "-"
    return f"{p:.2e}" if p < 1e-3 else f"{p:.3f}"


# ---------------------------------------------------------------------------
# CONSTRUCCION DE UNA COMPARACION A PARTIR DE PARES
# ---------------------------------------------------------------------------
def comparar(
    pares: list[tuple[bool, bool]],
    familia: str,
    metrica: str,
    a: str,
    b: str,
) -> Comparacion:
    """Construye una Comparacion a partir de pares de resultados binarios.

    Args:
        pares: Lista de tuplas (exito_a, exito_b), un par por caso evaluado.
        familia: Agrupacion del contraste.
        metrica: Nombre de la metrica evaluada.
        a: Defensa de referencia.
        b: Defensa comparada.

    Returns:
        Objeto Comparacion con exitos, discordantes y p-valor de McNemar.
        El campo `p_holm` queda como NaN hasta que se aplique `holm`.
    """
    # Totales de exito por defensa.
    ea = sum(x for x, _ in pares)
    eb = sum(y for _, y in pares)

    # Pares discordantes en cada direccion.
    sa = sum(1 for x, y in pares if x and not y)
    sb = sum(1 for x, y in pares if y and not x)

    return Comparacion(
        familia, metrica, a, b, len(pares), ea, eb, sa, sb, mcnemar_exacto(sa, sb)
    )
