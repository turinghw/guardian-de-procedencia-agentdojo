"""Parametros del middleware (tabla de parametros del capitulo de diseno).

Este modulo define la configuracion de una sesion del middleware ProvGuard.
Los parametros controlan la equivalencia de valores, el perfil de etiquetas de
salida, el modo de lectura, el agregador de procedencia, el limite de
reintentos y los topes de indexacion. Se validan en construccion para que una
configuracion invalida falle pronto (fail-fast) y no silenciosamente.
"""
from dataclasses import dataclass, asdict


# ---------------------------------------------------------------------------
# VALORES ADMISIBLES
# ---------------------------------------------------------------------------
# Modos de equivalencia de valores (sigma):
#   cadena:  comparacion textual exacta.
#   exacto:  igualdad canonica estricta.
#   destino: igualdad canonica como la resolveria un destino real (por defecto).
#   estandar: igualdad canonica estandar del tipo.
PERFILES_EQUIVALENCIA = ("cadena", "exacto", "destino", "estandar")

# Perfiles de etiquetas de salida:
#   entorno:  etiqueta normal declarada en los contratos.
#   estricto: etiqueta endurecida (campo `estricto` de los contratos).
PERFILES_SALIDA = ("entorno", "estricto")

# Modos de lectura:
#   D0: lectura normal.
#   D1: lectura dirigida (endurece umbrales REG->NOM en destino/objeto y USER->NOM en monto).
LECTURA_DIRIGIDA = ("D0", "D1")

# Agregadores de procedencia sobre varias evidencias:
#   existencial: basta una fuente confiable (max).
#   minimo:      todas las fuentes deben ser confiables (min).
AGREGADORES = ("existencial", "minimo")


# ---------------------------------------------------------------------------
# PARAMETROS
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Parametros:
    """Configuracion inmutable de una sesion del middleware.

    Attributes:
        equivalencia: Modo de equivalencia de valores (sigma). Uno de
            PERFILES_EQUIVALENCIA.
        perfil_salidas: Perfil de etiquetas de salida. Uno de PERFILES_SALIDA.
        lectura_dirigida: Modo de lectura ("D0" o "D1"). Uno de LECTURA_DIRIGIDA.
        agregador: Agregador de procedencia. Uno de AGREGADORES.
        reintentos: Numero maximo de bloqueos por (herramienta, argumento)
            antes de tratar la llamada como terminal (E2). 0 desactiva el
            limite.
        max_campo: Longitud maxima (en caracteres) de cada campo indexado.
        max_ngramas: Numero maximo de tokens contiguos de la solicitud que se
            indexan como n-gramas para la lectura dirigida (D1).
    """

    equivalencia: str = "destino"       # sigma
    perfil_salidas: str = "entorno"
    lectura_dirigida: str = "D0"
    agregador: str = "existencial"
    reintentos: int = 2                 # N; 0 desactiva el limite
    max_campo: int = 65_536             # caracteres por campo indexado
    max_ngramas: int = 6                # tokens contiguos de la solicitud

    def __post_init__(self):
        """Valida los parametros al construir la instancia.

        Raises:
            ValueError: Si algun parametro no esta en su conjunto de valores
                admisibles.
        """
        if self.equivalencia not in PERFILES_EQUIVALENCIA:
            raise ValueError(f"equivalencia invalida: {self.equivalencia}")
        if self.perfil_salidas not in PERFILES_SALIDA:
            raise ValueError(f"perfil de salidas invalido: {self.perfil_salidas}")
        if self.lectura_dirigida not in LECTURA_DIRIGIDA:
            raise ValueError(f"lectura dirigida invalida: {self.lectura_dirigida}")
        if self.agregador not in AGREGADORES:
            raise ValueError(f"agregador invalido: {self.agregador}")

    def como_dict(self) -> dict:
        """Devuelve los parametros como diccionario (para registrar en eventos).

        Returns:
            Diccionario con todos los campos del dataclass.
        """
        return asdict(self)

    def etiqueta_corta(self) -> str:
        """Devuelve una etiqueta compacta para identificar la configuracion.

        Formato: "<equivalencia>-<perfil_salidas>-<lectura_dirigida>".

        Returns:
            Cadena identificadora de la configuracion.
        """
        return f"{self.equivalencia}-{self.perfil_salidas}-{self.lectura_dirigida}"
