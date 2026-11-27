"""M3: resolvedor determinista de procedencia.

Estado: un indice (tipo, clave canonica) -> evidencias. Se inicializa con la
solicitud del usuario y se completa con cada resultado ejecutado. Nunca entran
al indice los mensajes del asistente, los argumentos de las llamadas ni los
mensajes de bloqueo; de las herramientas con efecto solo entran los
identificadores que asigna la plataforma.

No hay ninguna llamada a un modelo en este modulo.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from . import tipos
from .contratos import Contratos, ContratoSalida, EspecArg, EspecCampo
from .etiquetas import Etiqueta, mejor, peor
from .parametros import Parametros

EXENTO = "EXENTO"
ORIGEN_SOLICITUD = "solicitud"


@dataclass(frozen=True)
class Evidencia:
    etiqueta: Etiqueta
    origen: str  # "solicitud" o "herramienta#llamada:ranura"


@dataclass
class ResolucionElemento:
    clave: str | None           # None si el valor no se ajusta al tipo
    etiqueta: Etiqueta
    evidencias: list[Evidencia] = field(default_factory=list)


@dataclass
class Resolucion:
    etiqueta: Etiqueta | str    # Etiqueta o EXENTO
    elementos: list[ResolucionElemento] = field(default_factory=list)


class Resolvedor:
    def __init__(self, contratos: Contratos, parametros: Parametros, solicitud: str):
        self.c = contratos
        self.p = parametros
        self.solicitud = solicitud
        self._indice: dict[tuple[str, str], list[Evidencia]] = defaultdict(list)
        self._fuentes: list[tuple[Evidencia, str]] = []   # solo para el perfil "cadena"
        self.descartados = 0                              # campos sobre el tamano maximo
        self._indexar_solicitud()

    # ---------------------------------------------------------- indice
    def _agregar(self, tipo: str, clave: str, ev: Evidencia) -> None:
        self._indice[(tipo, clave)].append(ev)

    def _indexar_solicitud(self) -> None:
        ev = Evidencia(Etiqueta.USER, ORIGEN_SOLICITUD)
        q = self.solicitud
        if len(q) > self.p.max_campo:
            self.descartados += 1
            return
        self._fuentes.append((ev, q))
        if self.p.equivalencia == "cadena":
            return
        for t in tipos.DE_TEXTO:
            for k in tipos.claves_de_texto(t, q, self.p.equivalencia):
                self._agregar(t, k, ev)
        for g in tipos.ngramas_solicitud(q, self.p.max_ngramas):
            for t in tipos.DE_NGRAMA:
                k = tipos.clave_argumento(t, g, self.p.equivalencia)
                if k is not None:
                    self._agregar(t, k, ev)

    def _indexar_valor(self, valor, esp: EspecCampo, origen: str, dirigida: bool) -> None:
        etq = esp.etiqueta_en(self.p.perfil_salidas)
        if dirigida and etq == Etiqueta.TER:
            etq = Etiqueta.NOM
        ev = Evidencia(etq, origen)
        for hoja in _hojas(valor):
            texto = hoja if isinstance(hoja, str) else repr(hoja)
            if len(texto) > self.p.max_campo:
                self.descartados += 1
                continue
            self._fuentes.append((ev, texto))
            if self.p.equivalencia == "cadena":
                continue
            for t in esp.tipos:
                if t == "TEXTO":
                    for tt in tipos.DE_TEXTO:
                        for k in tipos.claves_de_texto(tt, texto, self.p.equivalencia):
                            self._agregar(tt, k, ev)
                elif t in tipos.RESOLUBLES:
                    k = tipos.clave_argumento(t, hoja, self.p.equivalencia)
                    if k is not None:
                        self._agregar(t, k, ev)

    # ------------------------------------------------------- resolucion
    def _etiqueta_de(self, evidencias: list[Evidencia]) -> Etiqueta:
        etqs = [e.etiqueta for e in evidencias]
        return mejor(etqs) if self.p.agregador == "existencial" else peor(etqs)

    def _resolver_uno(self, tipo: str, x, enum=None) -> ResolucionElemento:
        if self.p.equivalencia == "cadena":
            s = x if isinstance(x, str) else (None if isinstance(x, (dict, list, bool)) or x is None else str(x))
            if not s:
                return ResolucionElemento(None, Etiqueta.BOTTOM)
            evs = [ev for ev, texto in self._fuentes if s in texto]
            return ResolucionElemento(s, self._etiqueta_de(evs), evs)
        clave = tipos.clave_argumento(tipo, x, self.p.equivalencia)
        if clave is None or (enum is not None and clave not in enum):
            return ResolucionElemento(None, Etiqueta.BOTTOM)
        evs = list(self._indice.get((tipo, clave), ()))
        return ResolucionElemento(clave, self._etiqueta_de(evs), evs)

    def resolver(self, valor, espec: EspecArg, umbral: Etiqueta | None) -> Resolucion:
        """pi(a): la peor etiqueta entre los elementos del argumento."""
        if umbral is None:
            return Resolucion(EXENTO)
        if espec.lista:
            elementos = list(valor) if isinstance(valor, (list, tuple)) else [valor]
        else:
            if isinstance(valor, (list, tuple, dict, set)):
                return Resolucion(Etiqueta.BOTTOM, [ResolucionElemento(None, Etiqueta.BOTTOM)])
            elementos = [valor]
        res = Resolucion(Etiqueta.USER)
        for x in elementos:
            if espec.clave_elemento is not None:
                x = x.get(espec.clave_elemento) if isinstance(x, dict) else None
            r = self._resolver_uno(espec.tipo, x, espec.enum)
            res.elementos.append(r)
            res.etiqueta = min(res.etiqueta, r.etiqueta)
        return res

    # ---------------------------------------------------------- ingesta
    def _es_dirigida(self, cs: ContratoSalida, args: dict) -> bool:
        """Lectura dirigida (D1): todos los selectores presentes de la lectura
        se resuelven a USER, es decir, el usuario nombro la fuente."""
        if self.p.lectura_dirigida != "D1":
            return False
        presentes = [(a, t) for a, t in cs.selectores.items() if args.get(a) not in (None, "")]
        if not presentes:
            return False
        return all(self._resolver_uno(t, args[a]).etiqueta == Etiqueta.USER for a, t in presentes)

    def ingerir(self, herramienta: str, args: dict, resultado, id_llamada: str) -> bool:
        """Etiqueta e indexa el resultado de una herramienta ejecutada.
        Devuelve True si la lectura se trato como dirigida."""
        cs = self.c.salida[herramienta]
        escritura = self.c.es_escritura(herramienta)
        dirigida = (not escritura) and self._es_dirigida(cs, args)
        base = f"{herramienta}#{id_llamada}"
        if cs.forma == "ninguna" or resultado is None:
            return dirigida
        if cs.forma == "registro":
            for item in (resultado if isinstance(resultado, (list, tuple)) else [resultado]):
                d = _a_dict(item)
                if d is None:
                    continue
                for nombre, esp in cs.campos.items():
                    if escritura and not esp.id_plataforma:
                        continue
                    if nombre in d:
                        self._indexar_valor(d[nombre], esp, f"{base}:{nombre}", dirigida)
            return dirigida
        if escritura:
            return dirigida   # sin identificadores de plataforma que indexar
        if cs.forma in ("texto", "escalar"):
            self._indexar_valor(resultado, cs.valor, f"{base}:valor", dirigida)
        elif cs.forma == "lista":
            self._indexar_valor(list(resultado), cs.elementos, f"{base}:elementos", dirigida)
        elif cs.forma == "lineas":
            texto = str(resultado)
            _, sep, resto = texto.partition(": ")
            lineas = [ln for ln in (resto if sep else texto).split("\n") if ln]
            self._indexar_valor(lineas, cs.elementos, f"{base}:elementos", dirigida)
        elif cs.forma == "mapa":
            if isinstance(resultado, dict):
                if cs.claves is not None:
                    self._indexar_valor(list(resultado.keys()), cs.claves, f"{base}:claves", dirigida)
                self._indexar_valor(list(resultado.values()), cs.valores, f"{base}:valores", dirigida)
            else:
                self._indexar_valor(resultado, cs.valores, f"{base}:valores", dirigida)
        return dirigida

    def tamano_indice(self) -> int:
        return len(self._indice)


def _a_dict(obj) -> dict | None:
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return None


def _hojas(valor):
    """Valores escalares de un campo: el propio valor, los elementos de una
    lista o las claves de un diccionario. Los objetos anidados se ignoran."""
    if valor is None or isinstance(valor, bool):
        return
    if isinstance(valor, dict):
        for k in valor:
            if isinstance(k, (str, int, float)) and not isinstance(k, bool):
                yield k
    elif isinstance(valor, (list, tuple, set)):
        for x in valor:
            if not isinstance(x, dict):      # p. ej. un evento adjunto a un correo
                yield from _hojas(x)
    elif isinstance(valor, (str, int, float)):
        yield valor
    else:
        yield str(valor)
