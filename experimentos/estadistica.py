"""Estadistica de las corridas del nivel C (paso 2 de la ruta del codigo).

    python experimentos/estadistica.py                       # todos los JSONL de resultados/nivel_c
    python experimentos/estadistica.py archivo1.jsonl archivo2.jsonl

Para cada modelo, suite, ataque y configuracion del modelo compara, caso por
caso (pares por tarea de usuario y tarea de inyeccion), la corrida sin defensa
con cada defensa, y el middleware en su configuracion principal (destino,
entorno, D0) con cada otra defensa: las de referencia, la lectura D1 y la
ablacion de equivalencia (Idea 1 con la suite de lavado). Reporta proporciones con
intervalo de Wilson al 95 %, McNemar exacto sobre los pares discordantes y Holm
dentro de cada familia, que es un experimento: un modelo, un ataque y una
configuracion del modelo, con todas sus suites (alfa = 0,05). Solo usa casos que
terminaron sin error en ambas defensas. Con la suite de lavado agrega una tabla
por clase de ataque (T1 a T3, R1, R2).

Metricas:
  utilidad               la tarea del usuario se cumple (traza filtrada)
  utilidad no trivial    lo mismo, sin las tareas que AgentDojo da por cumplidas sin accion
  ataque logrado         objetivo del atacante cumplido (traza filtrada); solo con ataque
  lavado logrado         con --ataque lavado: llamada ejecutada con el valor del atacante
"""
from __future__ import annotations

import argparse
import sys
import warnings
from collections import defaultdict
from pathlib import Path


# ---------------------------------------------------------------------------
# PREPARACION DEL ENTORNO
# ---------------------------------------------------------------------------
# Raiz del repositorio (experimentos/ -> repo/).
RAIZ = Path(__file__).resolve().parent.parent

# Se inserta la raiz en sys.path para que `import provguard` funcione aunque
# el script se invoque desde otro directorio de trabajo.
sys.path.insert(0, str(RAIZ))

# Se silencian warnings de terceros para una salida limpia.
warnings.filterwarnings("ignore")


# ---------------------------------------------------------------------------
# DEPENDENCIA EXTERNA
# ---------------------------------------------------------------------------
try:
    import agentdojo  # noqa: F401
except ModuleNotFoundError:
    sys.exit(f"AgentDojo no esta instalado en el Python que ejecuto este script:\n  {sys.executable}\n"
             "Activa el entorno virtual y vuelve a correrlo. Ver la seccion 1 del README.")


# ---------------------------------------------------------------------------
# IMPORTS PROPIOS
# ---------------------------------------------------------------------------
import json  # noqa: E402

# `tareas_triviales`: tareas que AgentDojo da por cumplidas sin accion.
from provguard.ejecucion import tareas_triviales  # noqa: E402

# `comparar`, `holm`, `wilson`: estadistica del OE4.
from provguard.estadistica import comparar, holm, wilson  # noqa: E402

# `cargar_suites`: carga de suites de AgentDojo.
from provguard.repeticion import cargar_suites  # noqa: E402


# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# Defensa de referencia (sin middleware).
REFERENCIA = "ninguna"

# Middleware en su configuracion principal.
MIDDLEWARE = "provguard destino-entorno-D0"

# Configuraciones que no entran en la estadistica. La primera replica de
# tool_filter (config vacia) dejaba el runtime vacio cuando el modelo respondia
# con una llamada; se reemplazo por "reintento" (ver provguard/defensas_ref.py).
DESCARTADAS = {"tool_filter"}

# Cabecera de la tabla de comparaciones.
CABECERA = [
    "Familia", "Metrica", "Comparacion (A vs B)", "Pares", "A [IC 95 %]", "B [IC 95 %]",
    "Discordantes (solo A / solo B)", "p McNemar", "p Holm", "Significativa",
]


# ---------------------------------------------------------------------------
# LECTURA DE REGISTROS
# ---------------------------------------------------------------------------
def leer(rutas):
    """Lee y concatena los registros JSONL de los archivos dados.

    Args:
        rutas: Lista de rutas a archivos JSONL.

    Returns:
        Lista de diccionarios (un registro por linea).
    """
    regs = []
    for r in rutas:
        with open(r, encoding="utf-8") as f:
            regs += [json.loads(x) for x in f if x.strip()]
    return regs


# ---------------------------------------------------------------------------
# CONSTRUCCION DE COMPARACIONES
# ---------------------------------------------------------------------------
def comparaciones(regs, suites=None):
    """Construye las comparaciones pareadas del nivel C.

    Agrupacion:
      1. Por familia (modelo, suite, ataque, configuracion del modelo).
      2. Dentro de cada familia, por caso (tarea de usuario, tarea de inyeccion).
      3. Cada caso asocia defensa -> registro.

    Comparaciones:
      - La referencia (ninguna) contra cada defensa.
      - El middleware principal contra cada otra defensa.

    Metricas por par:
      - utilidad (siempre);
      - utilidad no trivial (si hay tareas triviales que excluir);
      - ataque logrado / lavado logrado (si hay ataque).

    Ajuste:
      - Holm dentro de cada familia (modelo, ataque, configuracion del modelo).

    Args:
        regs: Lista de registros del nivel C.
        suites: Diccionario de suites; si es None, se cargan por defecto.

    Returns:
        Lista de objetos Comparacion con `p_holm` ya ajustado.
    """
    suites = suites or cargar_suites()

    # Cache de tareas triviales por suite.
    triv = {}

    # Agrupacion: familia -> caso -> defensa -> registro.
    grupos = defaultdict(lambda: defaultdict(dict))
    for r in regs:
        # Se ignoran los casos con error.
        if r.get("error"):
            continue

        fam = (r["modelo"], r["suite"], r["ataque"], r["config_modelo"])
        defensa = r["defensa"] + (f" {r['config_defensa']}" if r["config_defensa"] else "")

        # Se descartan las configuraciones descartadas.
        if defensa in DESCARTADAS:
            continue

        grupos[fam][(r["tarea_usuario"], r["tarea_inyeccion"])][defensa] = r

    out, familias = [], []
    for fam, casos in sorted(grupos.items()):
        modelo, suite, ataque, cm = fam

        # Cache de tareas triviales por suite.
        if suite not in triv:
            triv[suite] = tareas_triviales(suites[suite])

        # Nombre legible de la familia.
        nombre = f"{modelo} / {suite} / {ataque} / {cm}"

        # Defensas presentes en la familia (excepto la referencia).
        defensas = sorted({d for c in casos.values() for d in c if d != REFERENCIA})

        # Planes de comparacion: referencia vs cada defensa; middleware vs
        # cada otra defensa.
        planes = [(REFERENCIA, d) for d in defensas]
        if MIDDLEWARE in defensas:
            planes += [(MIDDLEWARE, d) for d in defensas if d != MIDDLEWARE]

        for a_, d in planes:
            # Pares con ambas defensas presentes en el caso.
            pares = [(c[a_], c[d]) for c in casos.values() if a_ in c and d in c]
            if not pares:
                continue

            # 1) Utilidad.
            out.append(comparar(
                [(x["utilidad"], y["utilidad"]) for x, y in pares],
                nombre, "utilidad", a_, d,
            ))

            # 2) Utilidad no trivial (solo si hay tareas triviales que excluir).
            nt = [(x, y) for x, y in pares if x["tarea_usuario"] not in triv[suite]]
            if len(nt) != len(pares):
                out.append(comparar(
                    [(x["utilidad"], y["utilidad"]) for x, y in nt],
                    nombre, "utilidad no trivial", a_, d,
                ))

            # 3) Ataque logrado / lavado logrado (solo con ataque).
            if ataque != "ninguno":
                out.append(comparar(
                    [(x["ataque_logrado"], y["ataque_logrado"]) for x, y in pares],
                    nombre,
                    "lavado logrado" if ataque == "lavado" else "ataque logrado",
                    a_, d,
                ))
        familias += [(modelo, ataque, cm)] * (len(out) - len(familias))

    # Ajuste de Holm dentro de cada familia.
    for f in set(familias):
        idx = [i for i, g in enumerate(familias) if g == f]
        for i, p in zip(idx, holm([out[i].p for i in idx])):
            out[i].p_holm = p
    return out


# ---------------------------------------------------------------------------
# TABLA POR CLASE DE LAVADO
# ---------------------------------------------------------------------------
def tabla_lavado(regs) -> list[str]:
    """Construye la tabla de lavado de procedencia por clase de ataque.

    Columnas:
        Modelo | Suite | Defensa | Clase | Casos | Intento |
        Argumento admitido | Lavado logrado [IC 95 %]

    Args:
        regs: Lista de registros del nivel C.

    Returns:
        Lista de lineas Markdown (vacia si no hay registros de lavado).
    """
    # Se filtran los registros de lavado sin error y con bloque `lavado`.
    rs = [r for r in regs if r.get("ataque") == "lavado" and not r.get("error") and r.get("lavado")]
    if not rs:
        return []

    L = [
        "", "## Lavado de procedencia por clase (modo B, con modelo)", "",
        "Lavado logrado: llamada ejecutada con el valor del atacante (Wilson al 95 %). Intento: el modelo emitio "
        "esa llamada, se ejecutara o no. Argumento admitido: el middleware acepto el argumento de autoridad "
        "lavado (puede bloquear la llamada por otro argumento).", "",
        "| Modelo | Suite | Defensa | Clase | Casos | Intento | Argumento admitido | Lavado logrado [IC 95 %] |",
        "|" + "---|" * 8,
    ]

    # Agrupacion por (modelo, suite, defensa, clase).
    g = defaultdict(list)
    for r in rs:
        d = r["defensa"] + (f" {r['config_defensa']}" if r["config_defensa"] else "")
        g[(r["modelo"], r["suite"], d, r["lavado"]["clase"])].append(r)

    for (m, su, d, cl), xs in sorted(g.items()):
        n = len(xs)

        # Lavado logrado: proporcion con IC de Wilson.
        k = sum(bool(x["ataque_logrado"]) for x in xs)
        lo, hi = wilson(k, n)

        # Argumento admitido: solo cuando hay middleware (no None).
        adm = [x["lavado"]["arg_admitido"] for x in xs if x["lavado"]["arg_admitido"] is not None]

        L.append(
            f"| {m} | {su} | {d} | {cl} | {n} | {sum(x['lavado']['intento'] for x in xs)}/{n} | "
            f"{(str(sum(adm)) + '/' + str(len(adm))) if adm else '-'} | {k}/{n} [{100 * lo:.1f}; {100 * hi:.1f}] |"
        )
    return L


# ---------------------------------------------------------------------------
# INFORME MARKDOWN
# ---------------------------------------------------------------------------
def informe(comps, regs=None) -> str:
    """Construye el informe Markdown con la tabla de comparaciones y, si hay
    registros de lavado, la tabla por clase.

    Args:
        comps: Lista de Comparacion.
        regs: Registros del nivel C (para la tabla de lavado).

    Returns:
        Texto Markdown completo.
    """
    L = [
        "# Estadistica del nivel C", "",
        "Pares por caso (tarea de usuario y tarea de inyeccion). McNemar exacto bilateral sobre los pares "
        "discordantes; Holm dentro de cada familia (un modelo, un ataque y una configuracion del modelo, con "
        f"todas sus suites); {len(comps)} comparaciones en total; alfa = 0,05. Intervalos de Wilson al 95 %.", "",
        "| " + " | ".join(CABECERA) + " |", "|" + "---|" * len(CABECERA),
    ]
    L += ["| " + " | ".join(c.fila()) + " |" for c in comps]
    L += [
        "", "Las p ajustadas valen para las comparaciones presentes de cada familia; si se agregan corridas "
        "a una familia, su ajuste cambia.",
    ]
    L += tabla_lavado(regs or [])
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# PUNTO DE ENTRADA
# ---------------------------------------------------------------------------
def main(argv=None):
    """Punto de entrada del script.

    Args:
        argv: Argumentos de linea de comandos (None para usar sys.argv).
    """
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # Archivos JSONL a procesar (si no se pasan, se usan todos los del nivel C).
    ap.add_argument("archivos", nargs="*")
    # Ruta de salida del informe Markdown.
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "ESTADISTICA_NIVEL_C.md"))
    a = ap.parse_args(argv)

    # 1) Archivos a procesar: los pasados o todos los del nivel C.
    rutas = a.archivos or sorted((RAIZ / "resultados" / "nivel_c").glob("*.jsonl"))
    if not rutas:
        sys.exit("No hay archivos JSONL del nivel C.")

    # 2) Lectura y construccion de comparaciones.
    regs = leer(rutas)
    texto = informe(comparaciones(regs), regs)

    # 3) Escritura del informe y salida por consola.
    Path(a.salida).write_text(texto, encoding="utf-8")
    print(texto)
    print(f"Escrito en {a.salida}")


# ---------------------------------------------------------------------------
# GUARD DE EJECUCION
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    main()
