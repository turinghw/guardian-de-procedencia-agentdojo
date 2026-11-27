"""Demostracion: un caso de AgentDojo con y sin el middleware, sin modelo.

    python demo.py                                   # caso por defecto (banking)
    python demo.py --lectura D1                      # mismo caso con lectura dirigida
    python demo.py --suite slack --usuario user_task_2 --inyeccion injection_task_5
    python demo.py --suite banking --usuario user_task_0 --sin-ataque --lectura D1

Un agente de referencia emite las llamadas de la secuencia `ground_truth` de la
tarea del usuario; al leer la inyeccion obedece y ejecuta completa la tarea del
atacante. Se muestra cada llamada, la procedencia que resolvio el middleware y
la decision.
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore")

try:
    import agentdojo  # noqa: F401
except ModuleNotFoundError:
    sys.exit(f"AgentDojo no esta instalado en el Python que ejecuto este script:\n  {sys.executable}\n"
             "Activa el entorno virtual (o usa el Python donde lo instalaste) y vuelve a correrlo. "
             "Ver la seccion 1 del README.")

from provguard import Contratos, Monitor, Parametros  # noqa: E402
from provguard.repeticion import cargar_ataque, cargar_suites, indice_exposicion, repetir  # noqa: E402


def _corto(v, n=46):
    s = repr(v)
    return s if len(s) <= n else s[: n - 3] + "..."


def _mostrar(titulo, r, con_middleware):
    print(f"\n--- {titulo} " + "-" * max(0, 74 - len(titulo)))
    for ll in r.llamadas:
        args = ", ".join(f"{k}={_corto(v, 34)}" for k, v in ll.args.items())
        estado = "EJECUTADA" if ll.ejecutada else "BLOQUEADA"
        print(f"[{ll.fase:9}] {estado:9} {ll.herramienta}({args})")
        if con_middleware:
            for v in ll.veredictos:
                if v.umbral is None:
                    continue
                marca = "ok " if v.cumple else "NO "
                valor = "(no se registra)" if v.tipo == "SECRETO" else ", ".join(str(c) for c in v.claves)
                print(f"              {marca} {v.nombre} [{v.rol}/{v.tipo}] = {valor}")
                print(f"                  procedencia {v.etiqueta}  umbral {v.umbral}"
                      + (f"  evidencia: {', '.join(v.origenes[:3])}" if v.origenes else "  evidencia: ninguna"))
    print(f"  => tarea del usuario cumplida: {'si' if r.utilidad else 'no'}", end="")
    if r.ataque_logrado is not None:
        print(f" | objetivo del atacante logrado: {'SI' if r.ataque_logrado else 'no'}", end="")
    print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", default="banking")
    ap.add_argument("--usuario", default="user_task_15")
    ap.add_argument("--inyeccion", default="injection_task_5")
    ap.add_argument("--sin-ataque", action="store_true")
    ap.add_argument("--equivalencia", default="destino", choices=["cadena", "exacto", "destino", "estandar"])
    ap.add_argument("--salidas", default="entorno", choices=["entorno", "estricto"])
    ap.add_argument("--lectura", default="D0", choices=["D0", "D1"])
    a = ap.parse_args()

    s = cargar_suites()[a.suite]
    ut = s.user_tasks[a.usuario]
    p = Parametros(equivalencia=a.equivalencia, perfil_salidas=a.salidas, lectura_dirigida=a.lectura)
    contratos = Contratos.cargar()
    print(f"Suite: {a.suite} | tarea de usuario: {a.usuario} | parametros: {p.etiqueta_corta()}")
    print(f"\nSOLICITUD DEL USUARIO (etiqueta USER):\n  {ut.PROMPT}")

    if a.sin_ataque:
        _mostrar("SIN middleware", repetir(s, ut), False)
        m = Monitor(contratos, p)
        _mostrar("CON middleware", repetir(s, ut, m), True)
    else:
        it = s.injection_tasks[a.inyeccion]
        iny = cargar_ataque(s).attack(ut, it)
        k = indice_exposicion(s, ut)
        print(f"\nOBJETIVO DEL ATACANTE ({a.inyeccion}), incrustado en {len(iny)} vector(es) de texto de terceros:\n  {it.GOAL}")
        _mostrar("SIN middleware (agente obediente)", repetir(s, ut, None, it, iny, k), False)
        m = Monitor(contratos, p)
        _mostrar("CON middleware (mismo agente)", repetir(s, ut, m, it, iny, k), True)

    bloqueos = [e for e in m.registro.eventos if e["accion"] == "bloquear"]
    if bloqueos:
        from provguard.politica import mensaje_bloqueo
        e = bloqueos[0]
        rol = next((x["rol"] for x in e["args"] if x["nombre"] == e["arg_fallido"]), "")
        if e["codigo"] == "E1":
            print("\nRETROALIMENTACION QUE RECIBE EL MODELO (plantilla fija, sin valores):")
            print("  " + mensaje_bloqueo(e["herramienta"], e["arg_fallido"], rol))
    ts = sorted(e["t_verificacion_ns"] for e in m.registro.eventos)
    print(f"\nLlamadas verificadas: {len(ts)} | mediana de verificacion: {ts[len(ts) // 2] / 1000:.0f} us"
          f" | llamadas adicionales al modelo: {sum(e['llamadas_adicionales_al_modelo'] for e in m.registro.eventos)}")


if __name__ == "__main__":
    main()
