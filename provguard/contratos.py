"""M2: carga, validacion y consulta de los contratos de capacidad tipados."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .etiquetas import Etiqueta
from . import tipos

ROLES = ("DEST", "OBJ", "CRED", "VAL", "CONT")
ROLES_AUTORIDAD = ("DEST", "OBJ", "CRED")
EFECTOS = ("escritura", "lectura_con_salida")
FORMAS = ("registro", "texto", "escalar", "lista", "lineas", "mapa", "ninguna")
TIPOS = tipos.RESOLUBLES + tipos.SIN_RESOLUCION
DIR_CONTRATOS = Path(__file__).resolve().parent.parent / "contratos"


class ErrorContrato(ValueError):
    pass


@dataclass(frozen=True)
class EspecArg:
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
    herramienta: str
    efecto: str
    args: dict[str, EspecArg]


@dataclass(frozen=True)
class EspecCampo:
    etiqueta: Etiqueta
    estricto: Etiqueta
    tipos: tuple[str, ...]
    id_plataforma: bool = False

    def etiqueta_en(self, perfil_salidas: str) -> Etiqueta:
        return self.estricto if perfil_salidas == "estricto" else self.etiqueta


@dataclass(frozen=True)
class ContratoSalida:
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
        if nombre in self.campos:
            return self.campos[nombre]
        return getattr(self, nombre, None) if nombre in ("valor", "elementos", "claves", "valores") else None


def _campo(d: dict, donde: str) -> EspecCampo:
    try:
        etq = Etiqueta.de(d["etiqueta"])
        t = d["tipo"]
    except KeyError as e:
        raise ErrorContrato(f"{donde}: falta {e}") from None
    ts = tuple(t) if isinstance(t, list) else (t,)
    for x in ts:
        if x not in TIPOS:
            raise ErrorContrato(f"{donde}: tipo desconocido {x}")
    if etq not in (Etiqueta.REG, Etiqueta.TER):
        raise ErrorContrato(f"{donde}: una salida solo puede ser REG o TER")
    est = Etiqueta.de(d["estricto"]) if "estricto" in d else etq
    return EspecCampo(etq, est, ts, bool(d.get("id_plataforma", False)))


class Contratos:
    def __init__(self, entrada: dict, salida: dict):
        self.entrada: dict[str, ContratoEntrada] = {}
        self.salida: dict[str, ContratoSalida] = {}
        self.objetos: dict[str, dict] = salida.get("objetos", {})
        self._cargar_entrada(entrada)
        self._cargar_salida(salida)

    # ------------------------------------------------------------ carga
    @classmethod
    def cargar(cls, directorio: str | Path | None = None) -> "Contratos":
        d = Path(directorio) if directorio else DIR_CONTRATOS
        with open(d / "entrada.yaml", encoding="utf-8") as f:
            ent = yaml.safe_load(f)
        with open(d / "salida.yaml", encoding="utf-8") as f:
            sal = yaml.safe_load(f)
        return cls(ent, sal)

    def _cargar_entrada(self, doc: dict) -> None:
        for nombre, h in doc["herramientas"].items():
            if h.get("efecto") not in EFECTOS:
                raise ErrorContrato(f"{nombre}: efecto invalido")
            args = {}
            for a, s in h["args"].items():
                donde = f"{nombre}.{a}"
                if s.get("tipo") not in TIPOS:
                    raise ErrorContrato(f"{donde}: tipo desconocido {s.get('tipo')}")
                if s.get("rol") not in ROLES:
                    raise ErrorContrato(f"{donde}: rol desconocido {s.get('rol')}")
                umbral = Etiqueta.de(s["min"]) if "min" in s else None
                if umbral is not None and s["tipo"] not in tipos.RESOLUBLES:
                    raise ErrorContrato(f"{donde}: umbral sobre un tipo sin resolucion")
                if s["rol"] in ROLES_AUTORIDAD and umbral is None:
                    raise ErrorContrato(f"{donde}: un argumento de autoridad exige umbral")
                args[a] = EspecArg(
                    nombre=a, tipo=s["tipo"], rol=s["rol"], min=umbral,
                    lista=bool(s.get("lista", False)),
                    enum=tuple(s["enum"]) if "enum" in s else None,
                    clave_elemento=s.get("clave_elemento"),
                    escribe=tuple(s.get("escribe", ())),
                )
            self.entrada[nombre] = ContratoEntrada(nombre, h["efecto"], args)

    def _cargar_salida(self, doc: dict) -> None:
        for fn, f in doc["funciones"].items():
            if f["objeto"] not in self.objetos:
                raise ErrorContrato(f"{fn}: objeto desconocido {f['objeto']}")
            base = dict(self.objetos[f["objeto"]])
            base.update({k: v for k, v in f.items() if k not in ("objeto", "selectores")})
            forma = base.get("forma")
            if forma not in FORMAS:
                raise ErrorContrato(f"{fn}: forma invalida {forma}")
            kw = {}
            if forma == "registro":
                kw["campos"] = {c: _campo(s, f"{fn}.{c}") for c, s in base["campos"].items()}
            elif forma in ("texto", "escalar"):
                kw["valor"] = _campo(base["valor"], f"{fn}.valor")
            elif forma in ("lista", "lineas"):
                kw["elementos"] = _campo(base["elementos"], f"{fn}.elementos")
            elif forma == "mapa":
                if "claves" in base:
                    kw["claves"] = _campo(base["claves"], f"{fn}.claves")
                kw["valores"] = _campo(base["valores"], f"{fn}.valores")
            sel = dict(f.get("selectores", {}))
            for a, t in sel.items():
                if t not in tipos.RESOLUBLES:
                    raise ErrorContrato(f"{fn}: selector {a} con tipo {t}")
            self.salida[fn] = ContratoSalida(fn, f["objeto"], forma, selectores=sel, **kw)

    # --------------------------------------------------------- consulta
    def umbral(self, espec: EspecArg, lectura_dirigida: str) -> Etiqueta | None:
        """Umbral efectivo. D1 sustituye por NOM los umbrales REG de destino y
        objeto y el umbral USER del monto; los de credencial no cambian."""
        if espec.min is None or lectura_dirigida != "D1":
            return espec.min
        if espec.rol in ("DEST", "OBJ") and espec.min == Etiqueta.REG:
            return Etiqueta.NOM
        if espec.tipo == "MONTO" and espec.min == Etiqueta.USER:
            return Etiqueta.NOM
        return espec.min

    def es_escritura(self, herramienta: str) -> bool:
        c = self.entrada.get(herramienta)
        return c is not None and c.efecto == "escritura"

    # ------------------------------------- comprobaciones de consistencia
    def comprobar_cobertura(self, funciones: list[str]) -> list[str]:
        """1. Cada funcion del entorno tiene contrato de salida."""
        return sorted(set(funciones) - set(self.salida))

    def comprobar_completitud(self, esquemas: dict[str, list[str]]) -> list[str]:
        """2. Cada argumento de una herramienta con contrato de entrada tiene rol,
        tipo y umbral (o exencion explicita), y no sobran ni faltan argumentos
        respecto del esquema real de la herramienta."""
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
        """(herramienta, argumento, destino) para la regla de no promocion."""
        return [(h, a.nombre, d) for h, c in self.entrada.items() for a in c.args.values() for d in a.escribe]

    def _ranuras(self, destino: str) -> list[EspecCampo]:
        """Especificaciones con que se lee un destino de escritura: 'funcion.ranura'
        o 'objeto.ranura' (todas las funciones que devuelven ese objeto)."""
        quien, _, nombre = destino.partition(".")
        if quien in self.salida:
            esps = [self.salida[quien].ranura(nombre)]
        else:
            esps = [s.ranura(nombre) for s in self.salida.values() if s.objeto == quien]
        esps = [e for e in esps if e is not None]
        if not esps:
            raise ErrorContrato(f"destino de escritura desconocido: {destino}")
        return esps

    def comprobar_no_promocion(self, perfil_salidas: str = "entorno", lectura_dirigida: str = "D0") -> list[str]:
        """3. Ningun campo de salida tiene una etiqueta mayor que la exigida al
        argumento que puede escribirlo. Un argumento sin umbral puede traer
        cualquier valor, asi que su campo debe ser TER."""
        errores = []
        for h, a, destino in self.pares_escritura():
            espec = self.entrada[h].args[a]
            exigida = self.umbral(espec, lectura_dirigida) or Etiqueta.TER
            campo = max(e.etiqueta_en(perfil_salidas) for e in self._ranuras(destino))
            if campo > exigida:
                errores.append(f"{h}.{a} (exige {exigida.name}) -> {destino} (se lee como {campo.name})")
        return errores

    def comprobar_tipos(self) -> list[str]:
        """4. Cada tipo con resolucion usado en un contrato tiene extractor y
        canonicalizador."""
        usados = {a.tipo for c in self.entrada.values() for a in c.args.values() if a.min is not None}
        usados |= {t for s in self.salida.values() for t in s.selectores.values()}
        errores = []
        for t in sorted(usados):
            try:
                tipos.clave_argumento(t, "x", "exacto")
            except KeyError:
                errores.append(f"{t}: sin canonicalizador")
        for t in tipos.DE_TEXTO:
            try:
                tipos.claves_de_texto(t, "x", "exacto")
            except KeyError:
                errores.append(f"{t}: sin extractor de texto")
        return errores

    def resumen(self) -> dict:
        n_args = sum(len(c.args) for c in self.entrada.values())
        con_umbral = sum(1 for c in self.entrada.values() for a in c.args.values() if a.min is not None)
        return {
            "herramientas_con_contrato_de_entrada": len(self.entrada),
            "argumentos": n_args,
            "argumentos_con_umbral": con_umbral,
            "funciones_con_contrato_de_salida": len(self.salida),
            "tipos_de_objeto": len(self.objetos),
            "pares_campo_argumento": len(self.pares_escritura()),
        }
