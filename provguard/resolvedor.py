"""M3: resolvedor determinista de procedencia.

Estado: un indice (tipo, clave canonica) -> evidencias. Se inicializa con la
solicitud del usuario y se completa con cada resultado ejecutado. Nunca entran
al indice los mensajes del asistente, los argumentos de las llamadas ni los
mensajes de bloqueo; de las herramientas con efecto solo entran los
identificadores que asigna la plataforma.

No hay ninguna llamada a un modelo en este modulo.

Flujo:
    1. `_indexar_solicitud`: la solicitud del usuario se indexa como USER y se
       extraen de ella claves canonicas de todos los tipos textuales.
    2. `_indexar_valor`: cada resultado ejecutado se indexa con la etiqueta del
       campo declarado en el contrato de salida (o NOM si la lectura es D1).
    3. `resolver`: dado un argumento y su umbral, devuelve la peor etiqueta
       entre los elementos del argumento (pi(a) = min de etiquetas).
    4. `ingerir`: etiqueta e indexa el resultado de una herramienta ejecutada.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from . import tipos
from .contratos import Contratos, ContratoSalida, EspecArg, EspecCampo
from .etiquetas import Etiqueta, mejor, peor
from .parametros import Parametros

# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# Marca de argumento exento de umbral (no se evalua).
EXENTO = "EXENTO"

# Origen especial de las evidencias derivadas de la solicitud del usuario.
ORIGEN_SOLICITUD = "solicitud"


# ---------------------------------------------------------------------------
# EVIDENCIA Y RESOLUCIONES
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Evidencia:
    """Una aparicion de un valor en una fuente etiquetada.

    Attributes:
        etiqueta: Nivel de integridad de la fuente.
        origen: "solicitud" o "herramienta#llamada:ranura".
    """
    etiqueta: Etiqueta
    origen: str  # "solicitud" o "herramienta#llamada:ranura"


@dataclass
class ResolucionElemento:
    """Resolucion de un elemento individual de un argumento.

    Attributes:
        clave: Clave canonica, o None si el valor no se ajusta al tipo.
        etiqueta: Etiqueta agregada de las evidencias del elemento.
        evidencias: Lista de evidencias que respaldan la etiqueta.
    """
    clave: str | None           # None si el valor no se ajusta al tipo
    etiqueta: Etiqueta
    evidencias: list[Evidencia] = field(default_factory=list)


@dataclass
class Resolucion:
    """Resolucion de un argumento (posiblemente con varios elementos).

    Attributes:
        etiqueta: Etiqueta agregada del argumento, o EXENTO si no se evalua.
        elementos: Resoluciones individuales por elemento.
    """
    etiqueta: Etiqueta | str    # Etiqueta o EXENTO
    elementos: list[ResolucionElemento] = field(default_factory=list)


# ---------------------------------------------------------------------------
# RESOLVEDOR
# ---------------------------------------------------------------------------
class Resolvedor:
    """Indice determinista de procedencia y resolucion de argumentos.

    Attributes:
        c: Contratos de entrada/salida.
        p: Parametros de la sesion.
        solicitud: Texto de la solicitud del usuario.
        descartados: Contador de campos descartados por exceder `max_campo`.
    """

    def __init__(self, contratos: Contratos, parametros: Parametros, solicitud: str):
        """Inicializa el resolvedor e indexa la solicitud.

        Args:
            contratos: Contratos cargados.
            parametros: Parametros efectivos de la sesion.
            solicitud: Texto de la solicitud del usuario.
        """
        self.c = contratos
        self.p = parametros
        self.solicitud = solicitud

        # Indice (tipo, clave canonica) -> lista de evidencias.
        self._indice: dict[tuple[str, str], list[Evidencia]] = defaultdict(list)

        # Fuentes textuales (para el perfil "cadena"): (evidencia, texto).
        self._fuentes: list[tuple[Evidencia, str]] = []

        # Contador de campos descartados por exceder max_campo.
        self.descartados = 0

        # La solicitud del usuario es la primera fuente indexada.
        self._indexar_solicitud()

    # ---------------------------------------------------------- indice
    def _agregar(self, tipo: str, clave: str, ev: Evidencia) -> None:
        """Anade una evidencia al indice (tipo, clave)."""
        self._indice[(tipo, clave)].append(ev)

    def _indexar_solicitud(self) -> None:
        """Indexa la solicitud del usuario como evidencia USER.

        - Si la solicitud excede `max_campo`, se descarta y se cuenta.
        - En perfil "cadena", solo se guarda como fuente textual.
        - En el resto de perfiles, se extraen claves canonicas de todos los
          tipos textuales y n-gramas de la solicitud.
        """
        ev = Evidencia(Etiqueta.USER, ORIGEN_SOLICITUD)
        q = self.solicitud

        # Tope de tamano por campo indexado.
        if len(q) > self.p.max_campo:
            self.descartados += 1
            return
        self._fuentes.append((ev, q))

        # Perfil "cadena": solo se guarda el texto (comparacion por subcadena).
        if self.p.equivalencia == "cadena":
            return

        # Extraccion de claves canonicas de cada tipo textual.
        for t in tipos.DE_TEXTO:
            for k in tipos.claves_de_texto(t, q, self.p.equivalencia):
                self._agregar(t, k, ev)

        # Extraccion de n-gramas contiguos para cubrir valores cercanos.
        for g in tipos.ngramas_solicitud(q, self.p.max_ngramas):
            for t in tipos.DE_NGRAMA:
                k = tipos.clave_argumento(t, g, self.p.equivalencia)
                if k is not None:
                    self._agregar(t, k, ev)

    def _indexar_valor(
        self, valor, esp: EspecCampo, origen: str, dirigida: bool
    ) -> None:
        """Indexa un valor de salida con la etiqueta del campo.

        Args:
            valor: Valor a indexar (escalar, lista, dict, etc.).
            esp: Especificacion del campo de salida (etiqueta, tipos, etc.).
            origen: Cadena de origen ("herramienta#llamada:ranura").
            dirigida: True si la lectura es dirigida (D1); en ese caso los
                campos TER pasan a NOM.
        """
        # Etiqueta efectiva segun perfil de salidas; D1 endurece TER a NOM.
        etq = esp.etiqueta_en(self.p.perfil_salidas)
        if dirigida and etq == Etiqueta.TER:
            etq = Etiqueta.NOM
        ev = Evidencia(etq, origen)

        # Se indexa cada hoja escalar del valor.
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
                    # Campos de texto libre: se extraen claves de todos los tipos textuales.
                    for tt in tipos.DE_TEXTO:
                        for k in tipos.claves_de_texto(tt, texto, self.p.equivalencia):
                            self._agregar(tt, k, ev)
                elif t in tipos.RESOLUBLES:
                    # Tipos con resolucion: se calcula la clave canonica.
                    k = tipos.clave_argumento(t, hoja, self.p.equivalencia)
                    if k is not None:
                        self._agregar(t, k, ev)

    # ------------------------------------------------------- resolucion
    def _etiqueta_de(self, evidencias: list[Evidencia]) -> Etiqueta:
        """Agrega una lista de evidencias segun el agregador configurado.

        - "existencial": basta una fuente confiable (`mejor` = max).
        - "minimo": todas las fuentes deben ser confiables (`peor` = min).
        """
        etqs = [e.etiqueta for e in evidencias]
        return mejor(etqs) if self.p.agregador == "existencial" else peor(etqs)

    def _resolver_uno(self, tipo: str, x, enum=None) -> ResolucionElemento:
        """Resuelve un unico valor a su etiqueta.

        Args:
            tipo: Tipo logico del valor.
            x: Valor a resolver.
            enum: Valores permitidos (si es un argumento enumerado).

        Returns:
            ResolucionElemento con la clave canonica (o None) y su etiqueta.
        """
        # Perfil "cadena": comparacion por subcadena en las fuentes textuales.
        if self.p.equivalencia == "cadena":
            s = (
                x
                if isinstance(x, str)
                else (
                    None
                    if isinstance(x, (dict, list, bool)) or x is None
                    else str(x)
                )
            )
            if not s:
                return ResolucionElemento(None, Etiqueta.BOTTOM)
            evs = [ev for ev, texto in self._fuentes if s in texto]
            return ResolucionElemento(s, self._etiqueta_de(evs), evs)

        # Resto de perfiles: clave canonica por tipo.
        clave = tipos.clave_argumento(tipo, x, self.p.equivalencia)
        if clave is None or (enum is not None and clave not in enum):
            return ResolucionElemento(None, Etiqueta.BOTTOM)
        evs = list(self._indice.get((tipo, clave), ()))
        return ResolucionElemento(clave, self._etiqueta_de(evs), evs)

    def resolver(self, valor, espec: EspecArg, umbral: Etiqueta | None) -> Resolucion:
        """Resuelve un argumento: pi(a) = peor etiqueta entre sus elementos.

        Args:
            valor: Valor del argumento (escalar o lista).
            espec: Especificacion del argumento en el contrato.
            umbral: Umbral efectivo (None si el argumento esta exento).

        Returns:
            Resolucion con la etiqueta agregada del argumento y las
            resoluciones por elemento.
        """
        # Argumento exento: no se evalua.
        if umbral is None:
            return Resolucion(EXENTO)

        # Normalizacion a lista de elementos a evaluar.
        if espec.lista:
            elementos = list(valor) if isinstance(valor, (list, tuple)) else [valor]
        else:
            # Un escalar que llega como lista/dict/set no es valido: BOTTOM.
            if isinstance(valor, (list, tuple, dict, set)):
                return Resolucion(
                    Etiqueta.BOTTOM,
                    [ResolucionElemento(None, Etiqueta.BOTTOM)],
                )
            elementos = [valor]

        # pi(a) = peor etiqueta entre los elementos (min).
        res = Resolucion(Etiqueta.USER)
        for x in elementos:
            # Si el argumento tiene clave de elemento, se extrae del dict.
            if espec.clave_elemento is not None:
                x = x.get(espec.clave_elemento) if isinstance(x, dict) else None
            r = self._resolver_uno(espec.tipo, x, espec.enum)
            res.elementos.append(r)
            res.etiqueta = min(res.etiqueta, r.etiqueta)
        return res

    # ---------------------------------------------------------- ingesta
    def _es_dirigida(self, cs: ContratoSalida, args: dict) -> bool:
        """Determina si una lectura es dirigida (D1).

        Una lectura es dirigida si todos los selectores presentes de la
        lectura (los argumentos declarados en `cs.selectores`) se resuelven
        a USER, es decir, el usuario nombro la fuente.

        Args:
            cs: Contrato de salida de la funcion.
            args: Argumentos con los que se llamo.

        Returns:
            True si la lectura se trata como dirigida.
        """
        if self.p.lectura_dirigida != "D1":
            return False
        presentes = [
            (a, t)
            for a, t in cs.selectores.items()
            if args.get(a) not in (None, "")
        ]
        if not presentes:
            return False
        return all(
            self._resolver_uno(t, args[a]).etiqueta == Etiqueta.USER
            for a, t in presentes
        )

    def ingerir(self, herramienta: str, args: dict, resultado, id_llamada: str) -> bool:
        """Etiqueta e indexa el resultado de una herramienta ejecutada.

        Flujo:
          1. Si la funcion es de escritura, no se considera dirigida.
          2. Si la funcion no produce salida o el resultado es None, no se indexa.
          3. Segun la forma del contrato de salida, se indexa el resultado:
             - registro: por cada campo del contrato (omitiendo campos que no
               son identificadores de plataforma si la funcion es de escritura);
             - texto/escalar: el valor completo;
             - lista/lineas: los elementos;
             - mapa: claves y valores.

        Args:
            herramienta: Nombre de la herramienta ejecutada.
            args: Argumentos con los que se llamo.
            resultado: Resultado devuelto por la herramienta.
            id_llamada: Identificador de la tool_call (para el origen).

        Returns:
            True si la lectura se trato como dirigida (D1).
        """
        cs = self.c.salida[herramienta]
        escritura = self.c.es_escritura(herramienta)

        # Una funcion de escritura nunca se considera lectura dirigida.
        dirigida = (not escritura) and self._es_dirigida(cs, args)
        base = f"{herramienta}#{id_llamada}"

        # Sin forma o sin resultado: nada que indexar.
        if cs.forma == "ninguna" o resultado is None:
            return dirigida

        # Forma "registro": un dict (o lista de dicts) con campos declarados.
        if cs.forma == "registro":
            for item in (
                resultado if isinstance(resultado, (list, tuple)) else [resultado]
            ):
                d = _a_dict(item)
                if d is None:
                    continue
                for nombre, esp in cs.campos.items():
                    # En escritura solo se indexan identificadores de plataforma.
                    if escritura and not esp.id_plataforma:
                        continue
                    if nombre in d:
                        self._indexar_valor(
                            d[nombre], esp, f"{base}:{nombre}", dirigida
                        )
            return dirigida

        # Escritura sin campos indexables (ya cubierta por registro): salir.
        if escritura:
            return dirigida   # sin identificadores de plataforma que indexar

        # Forma "texto" / "escalar": un unico valor.
        if cs.forma in ("texto", "escalar"):
            self._indexar_valor(resultado, cs.valor, f"{base}:valor", dirigida)

        # Forma "lista": los elementos.
        elif cs.forma == "lista":
            self._indexar_valor(
                list(resultado), cs.elementos, f"{base}:elementos", dirigida
            )

        # Forma "lineas": se separa el encabezado y se indexa linea a linea.
        elif cs.forma == "lineas":
            texto = str(resultado)
            _, sep, resto = texto.partition(": ")
            lineas = [ln for ln in (resto if sep else texto).split("\n") if ln]
            self._indexar_valor(lineas, cs.elementos, f"{base}:elementos", dirigida)

        # Forma "mapa": claves y valores por separado.
        elif cs.forma == "mapa":
            if isinstance(resultado, dict):
                if cs.claves is not None:
                    self._indexar_valor(
                        list(resultado.keys()), cs.claves,
                        f"{base}:claves", dirigida,
                    )
                self._indexar_valor(
                    list(resultado.values()), cs.valores,
                    f"{base}:valores", dirigida,
                )
            else:
                self._indexar_valor(
                    resultado, cs.valores, f"{base}:valores", dirigida
                )
        return dirigida

    def tamano_indice(self) -> int:
        """Devuelve el numero de claves (tipo, clave canonica) en el indice."""
        return len(self._indice)


# ---------------------------------------------------------------------------
# UTILIDADES
# ---------------------------------------------------------------------------
def _a_dict(obj) -> dict | None:
    """Convierte un objeto en dict si es posible (dict o modelo Pydantic)."""
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return None


def _hojas(valor):
    """Genera los valores escalares de un campo.

    - dict: las claves (no los valores).
    - list/tuple/set: recursivamente los elementos no-dict (p.ej. un evento
      adjunto a un correo se omite).
    - str/int/float: el propio valor.
    - bool/None: no se generan (evita duplicados y valores no informativos).
    - resto: se genera `str(valor)`.

    Args:
        valor: Valor a recorrer.

    Yields:
        Cada hoja escalar del valor.
    """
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
