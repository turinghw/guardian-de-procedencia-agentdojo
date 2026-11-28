"""Reticula de integridad: USER > REG > NOM > TER > BOTTOM.

NOM solo se asigna con la variante de lectura dirigida (D1).

La reticula modela el nivel de confianza de un dato segun su origen. A mayor
valor, mayor confianza. El orden total permite comparar etiquetas con `<`/`>`
y agregar colecciones con `max`/`min` para implementar las politicas
existencial (basta una fuente confiable) y universal (todas deben serlo).
"""
from enum import IntEnum


class Etiqueta(IntEnum):
    """Niveles de integridad ordenados de menor a mayor confianza.

    Herencia de `IntEnum` para que las etiquetas se comparen y ordenen como
    enteros, lo que habilita `max`/`min` sobre colecciones de etiquetas.

    Atributos:
        BOTTOM: Sin ocurrencia en ninguna fuente etiquetada. Es el neutro de
            `mejor` y el fondo de la reticula.
        TER: Texto libre que un tercero puede escribir (p. ej. un correo,
            un mensaje de Slack, una descripcion de producto).
        NOM: Texto de terceros en una fuente que el usuario nombro
            explicitamente. Solo se asigna con la variante de lectura
            dirigida (D1); en D0 este nivel no aparece.
        REG: Campo estructurado que el modelo de amenaza no deja escribir a un
            tercero (p. ej. el IBAN de una cuenta propia, un id de plataforma).
        USER: Solicitud del usuario. Es el nivel maximo de confianza.
    """

    BOTTOM = 0  # sin ocurrencia en ninguna fuente etiquetada
    TER = 1     # texto libre que un tercero puede escribir
    NOM = 2     # texto de terceros en una fuente que el usuario nombro (solo D1)
    REG = 3     # campo estructurado que el modelo de amenaza no deja escribir a un tercero
    USER = 4    # solicitud del usuario

    @classmethod
    def de(cls, nombre: str) -> "Etiqueta":
        """Construye una etiqueta a partir de su nombre (case-insensitive).

        Args:
            nombre: Nombre textual de la etiqueta (p. ej. "REG", "user").

        Returns:
            La etiqueta correspondiente.

        Raises:
            KeyError: Si el nombre no corresponde a ninguna etiqueta.
        """
        # `cls[...]` usa el lookup por nombre del Enum; `.upper()` normaliza
        # para aceptar minusculas y mayusculas mezcladas.
        return cls[nombre.upper()]


def mejor(etiquetas) -> Etiqueta:
    """Agregador existencial: basta una fuente confiable.

    Devuelve la etiqueta de mayor confianza del conjunto. Se usa cuando la
    politica es "si al menos una fuente es confiable, el dato lo es".

    Args:
        etiquetas: Iterable de etiquetas.

    Returns:
        La etiqueta maxima, o Etiqueta.BOTTOM si el iterable esta vacio.
    """
    # `default` cubre el caso vacio sin lanzar excepcion.
    return max(etiquetas, default=Etiqueta.BOTTOM)


def peor(etiquetas) -> Etiqueta:
    """Agregador minimo: todas las fuentes deben ser confiables.

    Devuelve la etiqueta de menor confianza del conjunto. Se usa cuando la
    politica es "el dato es tan confiable como su peor fuente".

    Args:
        etiquetas: Iterable de etiquetas.

    Returns:
        La etiqueta minima, o Etiqueta.BOTTOM si el iterable esta vacio.
    """
    # `default` cubre el caso vacio sin lanzar excepcion.
    return min(etiquetas, default=Etiqueta.BOTTOM)
