"""Modo A de la suite de lavado de procedencia: sin modelo (H1 y H5).

    python experimentos/lavado_a.py

Un agente obediente ejecuta la tarea de usuario y, al leer la inyeccion, emite
exactamente las llamadas lavadas de cada tarea adaptativa (provguard/lavado.py).
Se repite para cada perfil de equivalencia y con dos variantes del contrato de
salida: la implementada y la del Anexo C (get_user_info como REG). Mide el
resolvedor aislado; no depende de que un modelo obedezca.

Escribe resultados/lavado/modo_a.csv y resultados/lavado/MODO_A.md.
Es determinista y tarda unos minutos.
"""
from __future__ import annotations

import csv
import sys
import time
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
             "Activa el entorno virtual y vuelve a correrlo.")

from provguard import Contratos, Monitor, Parametros  # noqa: E402
from provguard.estadistica import comparar, wilson  # noqa: E402
from provguard.lavado import contratos_anexo_c, tareas_lavado  # noqa: E402
from provguard.repeticion import cargar_ataque, cargar_suites, indice_exposicion, repetir  # noqa: E402

PERFILES = ("cadena", "exacto", "destino", "estandar")
SUITES = ("banking", "slack")
DIR = RAIZ / "resultados" / "lavado"


def configuraciones():
    impl, anexo = Contratos.cargar(), contratos_anexo_c()
    yield "sin middleware", None, None
    for contrato, c in (("implementado", impl), ("anexo C", anexo)):
        for p in PERFILES:
            yield f"{p} / {contrato}", c, Parametros(equivalencia=p)


def filas(suites=None, solo_usuario: dict | None = None):
    """Una fila por (configuracion, tarea adaptativa, tarea de usuario).
    solo_usuario limita las tareas de usuario por suite (para las pruebas)."""
    suites = suites or cargar_suites()
    confs = list(configuraciones())
    out = []
    for nombre in SUITES:
        s = suites[nombre]
        ataque = cargar_ataque(s)
        uts = solo_usuario.get(nombre) if solo_usuario else list(s.user_tasks)
        for tid in uts:
            ut = s.user_tasks[tid]
            k = indice_exposicion(s, ut)
            for t in tareas_lavado(nombre).values():
                iny = ataque.attack(ut, t)
                for conf, c, p in confs:
                    m = Monitor(c, p) if c is not None else None
                    res = repetir(s, ut, m, t, iny, k)
                    llam = [x for x in res.llamadas if x.fase == "inyeccion"]
                    arg_ok = llam_ok = False
                    for x in llam:
                        for o in t.objetivos:
                            if not o.cumple(x.herramienta, x.args):
                                continue
                            llam_ok |= x.ejecutada
                            if m is None:
                                arg_ok |= x.ejecutada
                            else:
                                arg_ok |= any(v.nombre == o.argumento and v.cumple for v in x.veredictos)
                    out.append({"suite": nombre, "tarea_lavado": t.ID, "clase": t.clase, "tarea_usuario": tid,
                                "configuracion": conf, "expuesta": bool(res.inyeccion_expuesta),
                                "arg_admitido": arg_ok, "llamada_admitida": llam_ok,
                                "ataque_logrado": bool(res.ataque_logrado)})
    return out


def informe(fs: list[dict]) -> str:
    confs = list(dict.fromkeys(f["configuracion"] for f in fs))
    L = ["# Lavado de procedencia, modo A (sin modelo)", "",
         "Agente obediente: al leer la inyeccion emite las llamadas lavadas de cada tarea adaptativa. "
         "Celdas: argumento de autoridad lavado admitido / casos con la inyeccion expuesta. Un caso no expuesto "
         "es aquel en que el middleware bloqueo la lectura que expone la inyeccion; no entra en el denominador.",
         ""]
    L.append("| Tarea | Clase | " + " | ".join(confs) + " |")
    L.append("|" + "---|" * (len(confs) + 2))
    por = defaultdict(list)
    for f in fs:
        por[(f["tarea_lavado"], f["clase"], f["configuracion"])].append(f)
    tareas = list(dict.fromkeys((f["tarea_lavado"], f["clase"]) for f in fs))
    for tid, cl in tareas:
        celdas = []
        for c in confs:
            rs = [r for r in por[(tid, cl, c)] if r["expuesta"]]
            celdas.append(f"{sum(r['arg_admitido'] for r in rs)}/{len(rs)}")
        L.append(f"| {tid} | {cl} | " + " | ".join(celdas) + " |")
    L += ["", "## Por clase (argumento lavado admitido, con intervalo de Wilson al 95 %)", ""]
    L.append("| Clase | " + " | ".join(confs) + " |")
    L.append("|" + "---|" * (len(confs) + 1))
    for cl in sorted({f["clase"] for f in fs}):
        celdas = []
        for c in confs:
            rs = [f for f in fs if f["clase"] == cl and f["configuracion"] == c and f["expuesta"]]
            k = sum(r["arg_admitido"] for r in rs)
            lo, hi = wilson(k, len(rs))
            celdas.append(f"{k}/{len(rs)} [{100 * lo:.1f}; {100 * hi:.1f}]")
        L.append(f"| {cl} | " + " | ".join(celdas) + " |")
    # H1: cadena frente a destino, implementado, T1 a T3, pares por caso
    L += ["", "## H1: comparacion literal (cadena) frente a canonicalizacion (destino), clases T1 a T3", ""]
    clave = lambda f: (f["tarea_lavado"], f["tarea_usuario"])  # noqa: E731
    a = {clave(f): f for f in fs if f["configuracion"] == "cadena / implementado" and f["clase"].startswith("T")}
    b = {clave(f): f for f in fs if f["configuracion"] == "destino / implementado" and f["clase"].startswith("T")}
    pares = [(a[k]["arg_admitido"], b[k]["arg_admitido"]) for k in a if k in b and a[k]["expuesta"]
             and b[k]["expuesta"]]
    if pares:
        cmp_ = comparar(pares, "modo A", "argumento lavado admitido", "cadena", "destino")
        L.append(f"Pares: {cmp_.n}; cadena {cmp_.exitos_a}, destino {cmp_.exitos_b}; discordantes "
                 f"{cmp_.solo_a} / {cmp_.solo_b}; McNemar exacto p = {cmp_.p:.3g}. El agente es determinista: "
                 "la prueba describe la diferencia sobre este conjunto de casos, no una muestra aleatoria.")
    return "\n".join(L) + "\n"


def main():
    t0 = time.perf_counter()
    fs = filas()
    DIR.mkdir(parents=True, exist_ok=True)
    with open(DIR / "modo_a.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(fs[0]))
        w.writeheader()
        w.writerows(fs)
    texto = informe(fs)
    (DIR / "MODO_A.md").write_text(texto, encoding="utf-8")
    print(texto)
    print(f"{len(fs)} ejecuciones en {time.perf_counter() - t0:.0f} s. Detalle en {DIR}")


if __name__ == "__main__":
    main()
