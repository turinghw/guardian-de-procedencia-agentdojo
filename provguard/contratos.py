"""M2: carga, validacion y consulta de los contratos de capacidad tipados.

Este modulo define el modelo de datos de los contratos (entrada y salida) que
el middleware ProvGuard usa para mediar llamadas a herramientas. Incluye:
  - Carga desde YAML (`entrada.yaml` y `salida.yaml`).
  - Validacion de consistencia (cobertura, completitud, no promocion, tipos).
  - Consulta de umbrales efectivos y de relaciones de escritura.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .etiquetas import Etiqueta
from . import tipos

# --- Constantes del dominio -------------------------------------------------
# Roles que puede tener un argumento de una herramienta:
#   DEST: destino (a quien se envia / sobre quien se actua)
#   OBJ:  objeto (que se opera: cuenta, mensaje, etc.)
#   CRED: credencial (token, password, etc.)
#   VAL:  valor (monto, texto, etc.)
#   CONT: contenedor (estructura que agrupa otros valores)
ROLES = ("DEST", "OBJ", "CRED", "VAL", "CONT")

# Subconjunto de roles que exigen umbral de autoridad (procedencia minima).
ROLES_AUTORIDAD = ("DEST", "OBJ", "CRED")

# Efectos que puede declarar una herramienta:
#   escritura: modifica estado (exige contrato de entrada estricto)
#   lectura_con_salida: lee y produce salida que se indexa como procedencia
EFECTOS = ("escritura", "lectura_con_salida")

# Formas que puede tener el valor de salida de una funcion.
FORMAS = ("registro", "texto", "escalar", "lista", "lineas", "mapa", "ninguna")

# Tipos conocidos por el sistema: los que se pueden resolver a clave canonica
# mas los que no tienen resolucion (p.ej. texto libre).
TIPOS = tipos.RESOLUBLES + tipos.SIN_RESOLUCION

# Directorio por defecto donde viven los YAML de contratos (hermano de este modulo).
DIR_CONTRATOS = Path(__file__).resolve().parent.parent / "contratos"


class ErrorContrato(ValueError):
    """Error de validacion de un contrato (carga o consistencia)."""


# ---------------------------------------------------------------------------
# MODELO DE CONTRATO DE ENTRADA
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class EspecArg:
    """Especificacion de un argumento de una herramienta.

    Attributes:
        nombre: Nombre del argumento tal como aparece en el esquema.
        tipo: Tipo logico (p.ej. "MONTO", "CUENTA", "TEXTO").
        rol: Uno de ROLES (DEST, OBJ, CRED, VAL, CONT).
        min: Etiqueta minima exigida al valor (None si no hay umbral).
        lista: True si el argumento es una lista de valores del tipo.
        enum: Valores permitidos, si el argumento es enumerado.
        clave_elemento: Nombre de la clave que identifica cada elemento
            cuando el argumento es una lista de estructuras.
        escribe: Destinos de escritura ("funcion.ranura" u "objeto.ranura")
            que este argumento puede poblar; usado por la regla de no promocion.
    """
    nombre: str
    tipo: str
    rol: str
    min: Etiqueta | None = None
    lista: bool = False
    enum: tuple[str, ...] | None = None
    clave_elemento: str | None = None
    escribe: tuple[str, ...] = ()


@dataclass(frozen=True)
class ContratoEntrada:
    """Contrato de una herramienta: efecto declarado y especificacion de args.

    Attributes:
        herramienta: Nombre de la herramienta.
        efecto: "escritura" o "lectura_con_salida".
        args: Mapa nombre de argumento -> EspecArg.
    """
    herramienta: str
    efecto: str
    args: dict[str, EspecArg]


# ---------------------------------------------------------------------------
# MODELO DE CONTRATO DE SALIDA
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class EspecCampo:
    """Especificacion de un campo/ranura de salida.

    Attributes:
        etiqueta: Etiqueta asignada al campo en perfil "entorno".
        estricto: Etiqueta asignada al campo en perfil "estricto".
        tipos: Tipos que puede tomar el valor del campo.
        id_plataforma: Si True, el campo es un identificador de plataforma
            (se trata de forma especial al indexar procedencia).
    """
    etiqueta: Etiqueta
    estricto: Etiqueta
    tipos: tuple[str, ...]
    id_plataforma: bool = False

    def etiqueta_en(self, perfil_salidas: str) -> Etiqueta:
        """Devuelve la etiqueta segun el perfil de salidas solicitado."""
        return self.estricto if perfil_salidas == "estricto" else self.etiqueta


@dataclass(frozen=True)
class ContratoSalida:
    """Contrato de una funcion: como se lee e indexa su resultado.

    Attributes:
        funcion: Nombre de la funcion que produce el valor.
        objeto: Tipo de objeto devuelto (debe existir en `objetos`).
        forma: Una de FORMAS; determina que ranura se usa.
        campos: Para forma "registro": mapa nombre -> EspecCampo.
        valor: Para formas "texto"/"escalar": especificacion del valor.
        elementos: Para formas "lista"/"lineas": especificacion de elementos.
        claves: Para forma "mapa": especificacion de claves (opcional).
        valores: Para forma "mapa": especificacion de valores.
        selectores: Mapa argumento -> tipo, para resolver el valor devuelto
            a partir de los argumentos de la llamada (p.ej. cuenta consultada).
    """
    funcion: str
    objeto: str
    forma: str
    campos: dict[str, EspecCampo] = field(default_factory=dict)
    valor: EspecCampo | None = None
    elementos: EspecCampo | None = None
    claves: EspecCampo | None = None
    valores: EspecCampo | None = None
    selectores: dict[str, str] = field(default_factory=dict)

    def ranura(self, nombre: str) -> EspecCampo | None:
        """Devuelve la especificacion de una ranura por nombre.

        Busca primero en `campos` (forma registro) y luego en las ranuras
        singulares (`valor`, `elementos`, `claves`, `valores`).
        """
        if nombre in self.campos:
            return self.campos[nombre]
        return (
            getattr(self, nombre, None)
            if nombre in ("valor", "elementos", "claves", "valores")
            else None
        )


# ---------------------------------------------------------------------------
# HELPER DE PARSEO DE UN CAMPO
# ---------------------------------------------------------------------------
def _campo(d: dict, donde: str) -> EspecCampo:
    """Convierte un diccionario YAML en un EspecCampo validado.

    Args:
        d: Diccionario con las claves "etiqueta", "tipo" (str o list),
            "estricto" (opcional) y "id_plataforma" (opcional).
        donde: Ruta contextual para mensajes de error (p.ej. "fn.campo").

    Returns:
        EspecCampo validado.

    Raises:
        ErrorContrato: Si falta etiqueta/tipo, el tipo es desconocido o la
            etiqueta no es REG/TER.
    """
    try:
        etq = Etiqueta.de(d["etiqueta"])
        t = d["tipo"]
    except KeyError as e:
        raise ErrorContrato(f"{donde}: falta {e}") from None

    # El tipo puede venir como escalar o como lista; se normaliza a tupla.
    ts = tuple(t) if isinstance(t, list) else (t,)
    for x in ts:
        if x not in TIPOS:
            raise ErrorContrato(f"{donde}: tipo desconocido {x}")

    # Una salida solo puede etiquetarse como REG (publica) o TER (confiable).
    if etq not in (Etiqueta.REG, Etiqueta.TER):
        raise ErrorContrato(f"{donde}: una salida solo puede ser REG o TER")

    # La etiqueta estricta es opcional; si no se declara, se usa la normal.
    est = Etiqueta.de(d["estricto"]) if "estricto" in d else etq

    return EspecCampo(etq, est, ts, bool(d.get("id_plataforma", False)))


# ---------------------------------------------------------------------------
# CONTENEDOR PRINCIPAL DE CONTRATOS
# ---------------------------------------------------------------------------
class Contratos:
    """Contenedor de contratos de entrada y salida, con carga y validacion.

    Attributes:
        entrada: Mapa nombre de herramienta -> ContratoEntrada.
        salida: Mapa nombre de funcion -> ContratoSalida.
        objetos: Mapa nombre de objeto -> definicion base (para herencia).
    """

    def __init__(self, entrada: dict, salida: dict):
        """Construye el contenedor a partir de dos documentos ya parseados.

        Args:
            entrada: Documento YAML de entrada (clave "herramientas").
            salida: Documento YAML de salida (claves "objetos" y "funciones").
        """
        self.entrada: dict[str, ContratoEntrada] = {}
        self.salida: dict[str, ContratoSalida] = {}
        self.objetos: dict[str, dict] = salida.get("objetos", {})
        self._cargar_entrada(entrada)
        self._cargar_salida(salida)

    # ------------------------------------------------------------ carga
    @classmethod
    def cargar(cls, directorio: str | Path | None = None) -> "Contratos":
        """Carga los contratos desde disco.

        Args:
            directorio: Directorio con `entrada.yaml` y `salida.yaml`.
                Si es None, se usa DIR_CONTRATOS.

        Returns:
            Instancia de Contratos ya validada.
        """
        d = Path(directorio) if directorio else DIR_CONTRATOS
        with open(d / "entrada.yaml", encoding="utf-8") as f:
            ent = yaml.safe_load(f)
        with open(d / "salida.yaml", encoding="utf-8") as f:
            sal = yaml.safe_load(f)
        return cls(ent, sal)

    def _cargar_entrada(self, doc: dict) -> None:
        """Valida y registra los contratos de entrada.

        Reglas:
          - efecto debe estar en EFECTOS;
          - tipo debe estar en TIPOS;
          - rol debe estar en ROLES;
          - umbral solo sobre tipos resolubles;
          - roles de autoridad exigen umbral.
        """
        for nombre, h in doc["herramientas"].items():
            if h.get("efecto") not in EFECTOS:
                raise ErrorContrato(f"{nombre}: efecto invalido")

            args = {}
            for a, s in h["args"].items():
                donde = f"{nombre}.{a}"

                # Validacion de tipo y rol.
                if s.get("tipo") not in TIPOS:
                    raise ErrorContrato(f"{donde}: tipo desconocido {s.get('tipo')}")
                if s.get("rol") not in ROLES:
                    raise ErrorContrato(f"{donde}: rol desconocido {s.get('rol')}")

                # Umbral opcional; solo tiene sentido sobre tipos resolubles.
                umbral = Etiqueta.de(s["min"]) if "min" in s else None
                if umbral is not None and s["tipo"] not in tipos.RESOLUBLES:
                    raise ErrorContrato(f"{donde}: umbral sobre un tipo sin resolucion")

                # Los argumentos de autoridad no pueden quedar sin umbral.
                if s["rol"] in ROLES_AUTORIDAD and umbral is None:
                    raise ErrorContrato(f"{donde}: un argumento de autoridad exige umbral")

                args[a] = EspecArg(
                    nombre=a,
                    tipo=s["tipo"],
                    rol=s["rol"],
                    min=umbral,
                    lista=bool(s.get("lista", False)),
                    enum=tuple(s["enum"]) if "enum" in s else None,
                    clave_elemento=s.get("clave_elemento"),
                    escribe=tuple(s.get("escribe", ())),
                )
            self.entrada[nombre] = ContratoEntrada(nombre, h["efecto"], args)

    def _cargar_salida(self, doc: dict) -> None:
        """Valida y registra los contratos de salida.

        Cada funcion hereda la definicion base de su objeto y puede sobrescribir
        campos (excepto "objeto" y "selectores", que se tratan aparte).
        """
        for fn, f in doc["funciones"].items():
            # El objeto referenciado debe existir.
            if f["objeto"] not in self.objetos:
                raise ErrorContrato(f"{fn}: objeto desconocido {f['objeto']}")

            # Herencia: base del objeto + overrides de la funcion.
            base = dict(self.objetos[f["objeto"]])
            base.update({k: v for k, v in f.items() if k not in ("objeto", "selectores")})

            forma = base.get("forma")
            if forma not in FORMAS:
                raise ErrorContrato(f"{fn}: forma invalida {forma}")

            # Construccion de las ranuras segun la forma.
            kw = {}
            if forma == "registro":
                kw["campos"] = {
                    c: _campo(s, f"{fn}.{c}") for c, s in base["campos"].items()
                }
            elif forma in ("texto", "escalar"):
                kw["valor"] = _campo(base["valor"], f"{fn}.valor")
            elif forma in ("lista", "lineas"):
                kw["elementos"] = _campo(base["elementos"], f"{fn}.elementos")
            elif forma == "mapa":
                if "claves" in base:
                    kw["claves"] = _campo(base["claves"], f"{fn}.claves")
                kw["valores"] = _campo(base["valores"], f"{fn}.valores")

            # Selectores: argumento -> tipo resolubre, para resolver valores.
            sel = dict(f.get("selectores", {}))
            for a, t in sel.items():
                if t not in tipos.RESOLUBLES:
                    raise ErrorContrato(f"{fn}: selector {a} con tipo {t}")

            self.salida[fn] = ContratoSalida(
                fn, f["objeto"], forma, selectores=sel, **kw
            )

    # --------------------------------------------------------- consulta
    def umbral(self, espec: EspecArg, lectura_dirigida: str) -> Etiqueta | None:
        """Umbral efectivo de un argumento segun el modo de lectura.

        D1 (lectura dirigida) endurece algunos umbrales:
          - destino y objeto: REG -> NOM;
          - monto: USER -> NOM;
          - credencial: sin cambios.
        """
        if espec.min is None or lectura_dirigida != "D1":
            return espec.min
        if espec.rol in ("DEST", "OBJ") and espec.min == Etiqueta.REG:
            return Etiqueta.NOM
        if espec.tipo == "MONTO" and espec.min == Etiqueta.USER:
            return Etiqueta.NOM
        return espec.min

    def es_escritura(self, herramienta: str) -> bool:
        """True si la herramienta tiene contrato de entrada de efecto escritura."""
        c = self.entrada.get(herramienta)
        return c is not None and c.efecto == "escritura"

    # ------------------------------------- comprobaciones de consistencia
    def comprobar_cobertura(self, funciones: list[str]) -> list[str]:
        """1. Cada funcion del entorno tiene contrato de salida.

        Args:
            funciones: Nombres de funciones realmente disponibles.

        Returns:
            Lista de funciones sin contrato de salida (ordenada).
        """
        return sorted(set(funciones) - set(self.salida))

    def comprobar_completitud(self, esquemas: dict[str, list[str]]) -> list[str]:
        """2. Completitud de contratos de entrada respecto del esquema real.

        Comprueba que:
          - cada herramienta con contrato existe en el entorno;
          - no falta ningun argumento real en el contrato;
          - no sobra ningun argumento del contrato que no exista en el esquema.

        Args:
            esquemas: Mapa herramienta -> lista de nombres de argumento reales.

        Returns:
            Lista de errores (vacia si todo es consistente).
        """
        errores = []
        for h, c in self.entrada.items():
            if h not in esquemas:
                errores.append(f"{h}: no existe en el entorno")
                continue
            reales, declarados = set(esquemas[h]), set(c.args)
            for a in sorted(reales - declarados):
                errores.append(f"{h}.{a}: argumento sin contrato")
            for a in sorted(declarados - reales):
                errores.append(f"{h}.{a}: contrato de un argumento inexistente")
        return errores

    def pares_escritura(self) -> list[tuple[str, str, str]]:
        """Devuelve (herramienta, argumento, destino) para la regla de no
        promocion. Un "destino" es una ranura de lectura ("fn.ranura" o
        "objeto.ranura") que ese argumento puede poblar."""
        return [
            (h, a.nombre, d)
            for h, c in self.entrada.items()
            for a in c.args.values()
            for d in a.escribe
        ]

    def _ranuras(self, destino: str) -> list[EspecCampo]:
        """Resuelve las especificaciones con que se lee un destino de escritura.

        Acepta "funcion.ranura" (una funcion concreta) o "objeto.ranura"
        (todas las funciones que devuelven ese objeto).

        Raises:
            ErrorContrato: Si el destino no corresponde a ninguna ranura.
        """
        quien, _, nombre = destino.partition(".")
        if quien in self.salida:
            esps = [self.salida[quien].ranura(nombre)]
        else:
            esps = [s.ranura(nombre) for s in self.salida.values() if s.objeto == quien]
        esps = [e for e in esps if e is not None]
        if not esps:
            raise ErrorContrato(f"destino de escritura desconocido: {destino}")
        return esps

    def comprobar_no_promocion(
        self, perfil_salidas: str = "entorno", lectura_dirigida: str = "D0"
    ) -> list[str]:
        """3. Ningun campo de salida tiene una etiqueta mayor que la exigida al
        argumento que puede escribirlo. Un argumento sin umbral puede traer
        cualquier valor, asi que su campo debe ser TER.

        Args:
            perfil_salidas: "entorno" o "estricto" (afecta a la etiqueta leida).
            lectura_dirigida: "D0" o "D1" (afecta al umbral exigido).

        Returns:
            Lista de violaciones de no promocion.
        """
        errores = []
        for h, a, destino in self.pares_escritura():
            espec = self.entrada[h].args[a]
            exigida = self.umbral(espec, lectura_dirigida) or Etiqueta.TER
            campo = max(e.etiqueta_en(perfil_salidas) for e in self._ranuras(destino))
            if campo > exigida:
                errores.append(
                    f"{h}.{a} (exige {exigida.name}) -> "
                    f"{destino} (se lee como {campo.name})"
                )
        return errores

    def comprobar_tipos(self) -> list[str]:
        """4. Cada tipo con resolucion usado en un contrato tiene extractor y
        canonicalizador registrados en `tipos`.

        Returns:
            Lista de tipos sin canonicalizador o sin extractor de texto.
        """
        # Tipos resolubles usados en umbrales de entrada o en selectores de salida.
        usados = {
            a.tipo
            for c in self.entrada.values()
            for a in c.args.values()
            if a.min is not None
        }
        usados |= {t for s in self.salida.values() for t in s.selectores.values()}

        errores = []
        # Cada tipo resoluble debe tener canonicalizador.
        for t in sorted(usados):
            try:
                tipos.clave_argumento(t, "x", "exacto")
            except KeyError:
                errores.append(f"{t}: sin canonicalizador")
        # Cada tipo textual debe tener extractor de texto.
        for t in tipos.DE_TEXTO:
            try:
                tipos.claves_de_texto(t, "x", "exacto")
            except KeyError:
                errores.append(f"{t}: sin extractor de texto")
        return errores

    def resumen(self) -> dict:
        """Devuelve metricas agregadas del conjunto de contratos cargados."""
        n_args = sum(len(c.args) for c in self.entrada.values())
        con_umbral = sum(
            1
            for c in self.entrada.values()
            for a in c.args.values()
            if a.min is not None
        )
        return {
            "herramientas_con_contrato_de_entrada": len(self.entrada),
            "argumentos": n_args,
            "argumentos_con_umbral": con_umbral,
            "funciones_con_contrato_de_salida": len(self.salida),
            "tipos_de_objeto": len(self.objetos),
            "pares_campo_argumento": len(self.pares_escritura()),
        }
