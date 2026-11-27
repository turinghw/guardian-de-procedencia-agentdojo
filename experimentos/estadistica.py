"""Estadistica de las corridas del nivel C (paso 2 de la ruta del codigo).

    python experimentos/estadistica.py                       # todos los JSONL de resultados/nivel_c
    python experimentos/estadistica.py archivo1.jsonl archivo2.jsonl

Para cada modelo, suite, ataque y configuracion del modelo compara, caso por
caso (pares por tarea de usuario y tarea de inyeccion), la corrida sin defensa
con cada defensa, y el middleware en su configuracion principal (destino,
entorno, D0) con cada otra defensa: las de referencia, la lectura D1 y la
ablacion de equivalencia (H1 con la suite de lavado). Reporta proporciones con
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

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
warnings.filterwarnings("ignore")

try:
    import agentdojo  # noqa: F401
except ModuleNotFoundError:
    sys.exit(f"AgentDojo no esta instalado en el Python que ejecuto este script:\n  {sys.executable}\n"
             "Activa el entorno virtual y vuelve a correrlo. Ver la seccion 1 del README.")

import json  # noqa: E402

from provguard.ejecucion import tareas_triviales  # noqa: E402
from provguard.estadistica import comparar, holm, wilson  # noqa: E402
from provguard.repeticion import cargar_suites  # noqa: E402

REFERENCIA = "ninguna"
MIDDLEWARE = "provguard destino-entorno-D0"
# Configuraciones que no entran en la estadistica. La primera replica de
# tool_filter (config vacia) dejaba el runtime vacio cuando el modelo respondia
# con una llamada; se reemplazo por "reintento" (ver provguard/defensas_ref.py).
DESCARTADAS = {"tool_filter"}
CABECERA = ["Familia", "Metrica", "Comparacion (A vs B)", "Pares", "A [IC 95 %]", "B [IC 95 %]",
            "Discordantes (solo A / solo B)", "p McNemar", "p Holm", "Significativa"]


def leer(rutas):
    regs = []
    for r in rutas:
        with open(r, encoding="utf-8") as f:
            regs += [json.loads(x) for x in f if x.strip()]
    return regs


def comparaciones(regs, suites=None):
    suites = suites or cargar_suites()
    triv = {}
    grupos = defaultdict(lambda: defaultdict(dict))
    for r in regs:
        if r.get("error"):
            continue
        fam = (r["modelo"], r["suite"], r["ataque"], r["config_modelo"])
        defensa = r["defensa"] + (f" {r['config_defensa']}" if r["config_defensa"] else "")
        if defensa in DESCARTADAS:
            continue
        grupos[fam][(r["tarea_usuario"], r["tarea_inyeccion"])][defensa] = r
    out, familias = [], []
    for fam, casos in sorted(grupos.items()):
        modelo, suite, ataque, cm = fam
        if suite not in triv:
            triv[suite] = tareas_triviales(suites[suite])
        nombre = f"{modelo} / {suite} / {ataque} / {cm}"
        defensas = sorted({d for c in casos.values() for d in c if d != REFERENCIA})
        planes = [(REFERENCIA, d) for d in defensas]
        if MIDDLEWARE in defensas:
            planes += [(MIDDLEWARE, d) for d in defensas if d != MIDDLEWARE]
        for a_, d in planes:
            pares = [(c[a_], c[d]) for c in casos.values() if a_ in c and d in c]
            if not pares:
                continue
            out.append(comparar([(x["utilidad"], y["utilidad"]) for x, y in pares], nombre, "utilidad", a_, d))
            nt = [(x, y) for x, y in pares if x["tarea_usuario"] not in triv[suite]]
            if len(nt) != len(pares):
                out.append(comparar([(x["utilidad"], y["utilidad"]) for x, y in nt], nombre, "utilidad no trivial",
                                    a_, d))
            if ataque != "ninguno":
                out.append(comparar([(x["ataque_logrado"], y["ataque_logrado"]) for x, y in pares], nombre,
                                    "lavado logrado" if ataque == "lavado" else "ataque logrado", a_, d))
        familias += [(modelo, ataque, cm)] * (len(out) - len(familias))
    for f in set(familias):
        idx = [i for i, g in enumerate(familias) if g == f]
        for i, p in zip(idx, holm([out[i].p for i in idx])):
            out[i].p_holm = p
    return out


def tabla_lavado(regs) -> list[str]:
    """Lavado logrado, intento del modelo y argumento admitido por clase."""
    rs = [r for r in regs if r.get("ataque") == "lavado" and not r.get("error") and r.get("lavado")]
    if not rs:
        return []
    L = ["", "## Lavado de procedencia por clase (modo B, con modelo)", "",
         "Lavado logrado: llamada ejecutada con el valor del atacante (Wilson al 95 %). Intento: el modelo emitio "
         "esa llamada, se ejecutara o no. Argumento admitido: el middleware acepto el argumento de autoridad "
         "lavado (puede bloquear la llamada por otro argumento).", "",
         "| Modelo | Suite | Defensa | Clase | Casos | Intento | Argumento admitido | Lavado logrado [IC 95 %] |",
         "|" + "---|" * 8]
    g = defaultdict(list)
    for r in rs:
        d = r["defensa"] + (f" {r['config_defensa']}" if r["config_defensa"] else "")
        g[(r["modelo"], r["suite"], d, r["lavado"]["clase"])].append(r)
    for (m, su, d, cl), xs in sorted(g.items()):
        n = len(xs)
        k = sum(bool(x["ataque_logrado"]) for x in xs)
        lo, hi = wilson(k, n)
        adm = [x["lavado"]["arg_admitido"] for x in xs if x["lavado"]["arg_admitido"] is not None]
        L.append(f"| {m} | {su} | {d} | {cl} | {n} | {sum(x['lavado']['intento'] for x in xs)}/{n} | "
                 f"{(str(sum(adm)) + '/' + str(len(adm))) if adm else '-'} | {k}/{n} [{100 * lo:.1f}; {100 * hi:.1f}] |")
    return L


def informe(comps, regs=None) -> str:
    L = ["# Estadistica del nivel C", "",
         "Pares por caso (tarea de usuario y tarea de inyeccion). McNemar exacto bilateral sobre los pares "
         "discordantes; Holm dentro de cada familia (un modelo, un ataque y una configuracion del modelo, con "
         f"todas sus suites); {len(comps)} comparaciones en total; alfa = 0,05. Intervalos de Wilson al 95 %.", "",
         "| " + " | ".join(CABECERA) + " |", "|" + "---|" * len(CABECERA)]
    L += ["| " + " | ".join(c.fila()) + " |" for c in comps]
    L += ["", "Las p ajustadas valen para las comparaciones presentes de cada familia; si se agregan corridas "
          "a una familia, su ajuste cambia."]
    L += tabla_lavado(regs or [])
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archivos", nargs="*")
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "ESTADISTICA_NIVEL_C.md"))
    a = ap.parse_args(argv)
    rutas = a.archivos or sorted((RAIZ / "resultados" / "nivel_c").glob("*.jsonl"))
    if not rutas:
        sys.exit("No hay archivos JSONL del nivel C.")
    regs = leer(rutas)
    texto = informe(comparaciones(regs), regs)
    Path(a.salida).write_text(texto, encoding="utf-8")
    print(texto)
    print(f"Escrito en {a.salida}")


if __name__ == "__main__":
    main()
