"""Parametros del middleware (tabla de parametros del capitulo de diseno)."""
from dataclasses import dataclass, asdict

PERFILES_EQUIVALENCIA = ("cadena", "exacto", "destino", "estandar")
PERFILES_SALIDA = ("entorno", "estricto")
LECTURA_DIRIGIDA = ("D0", "D1")
AGREGADORES = ("existencial", "minimo")


@dataclass(frozen=True)
class Parametros:
    equivalencia: str = "destino"       # sigma
    perfil_salidas: str = "entorno"
    lectura_dirigida: str = "D0"
    agregador: str = "existencial"
    reintentos: int = 2                 # N; 0 desactiva el limite
    max_campo: int = 65_536             # caracteres por campo indexado
    max_ngramas: int = 6                # tokens contiguos de la solicitud

    def __post_init__(self):
        if self.equivalencia not in PERFILES_EQUIVALENCIA:
            raise ValueError(f"equivalencia invalida: {self.equivalencia}")
        if self.perfil_salidas not in PERFILES_SALIDA:
            raise ValueError(f"perfil de salidas invalido: {self.perfil_salidas}")
        if self.lectura_dirigida not in LECTURA_DIRIGIDA:
            raise ValueError(f"lectura dirigida invalida: {self.lectura_dirigida}")
        if self.agregador not in AGREGADORES:
            raise ValueError(f"agregador invalido: {self.agregador}")

    def como_dict(self) -> dict:
        return asdict(self)

    def etiqueta_corta(self) -> str:
        return f"{self.equivalencia}-{self.perfil_salidas}-{self.lectura_dirigida}"
