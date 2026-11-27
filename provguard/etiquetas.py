"""Reticula de integridad: USER > REG > NOM > TER > BOTTOM.

NOM solo se asigna con la variante de lectura dirigida (D1).
"""
from enum import IntEnum


class Etiqueta(IntEnum):
    BOTTOM = 0  # sin ocurrencia en ninguna fuente etiquetada
    TER = 1     # texto libre que un tercero puede escribir
    NOM = 2     # texto de terceros en una fuente que el usuario nombro (solo D1)
    REG = 3     # campo estructurado que el modelo de amenaza no deja escribir a un tercero
    USER = 4    # solicitud del usuario

    @classmethod
    def de(cls, nombre: str) -> "Etiqueta":
        return cls[nombre.upper()]


def mejor(etiquetas) -> Etiqueta:
    """Agregador existencial: basta una fuente confiable."""
    return max(etiquetas, default=Etiqueta.BOTTOM)


def peor(etiquetas) -> Etiqueta:
    """Agregador minimo: todas las fuentes deben ser confiables."""
    return min(etiquetas, default=Etiqueta.BOTTOM)
