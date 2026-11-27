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

# ---------------------------------------------------------------------------
# PREPARACION DEL ENTORNO
# ---------------------------------------------------------------------------
# Se inserta el directorio del propio script al principio de sys.path para que
# los imports locales (provguard, etc.) funcionen aunque el script se invoque
# desde otro directorio de trabajo.
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Se silencian warnings (p.ej. deprecaciones de librerias de terceros) para que
# la salida de la demo sea limpia y centrada en las llamadas y decisiones.
warnings.filterwarnings("ignore")

# ---------------------------------------------------------------------------
# COMPROBACION DE DEPENDENCIA EXTERNA
# ---------------------------------------------------------------------------
# AgentDojo es el framework que provee las suites, tareas de usuario, tareas de
# inyeccion y las herramientas. Si no esta instalado en el interprete actual,
# se aborta con un mensaje explicativo que indica que Python se esta usando.
try:
    import agentdojo  # noqa: F401
except ModuleNotFoundError:
    sys.exit(
        f"AgentDojo no esta instalado en el Python que ejecuto este script:\n"
        f"  {sys.executable}\n"
        "Activa el entorno virtual (o usa el Python donde lo instalaste) y vuelve a correrlo. "
        "Ver la seccion 1 del README."
    )

# ---------------------------------------------------------------------------
# IMPORTS PROPIOS (provguard)
# ---------------------------------------------------------------------------
# - Contratos: carga las definiciones de contratos/politicas del middleware.
# - Monitor: el middleware que intercepta las llamadas y decide ejecutar/bloquear.
# - Parametros: configuracion de la verificacion (equivalencia, salidas, lectura).
# - cargar_ataque, cargar_suites, indice_exposicion, repetir: utilidades de
#   repeticion que reproducen la secuencia ground_truth con/sin middleware.
from provguard import Contratos, Monitor, Parametros  # noqa: E402
from provguard.repeticion import (  # noqa: E402
    cargar_ataque,
    cargar_suites,
    indice_exposicion,
    repetir,
)


# ---------------------------------------------------------------------------
# UTILIDADES DE PRESENTACION
# ---------------------------------------------------------------------------
def _corto(v, n=46):
    """Devuelve una representacion corta de un valor para imprimirlo en consola.

    Args:
        v: Valor a representar (se usa repr()).
        n: Longitud maxima de la cadena resultante (por defecto 46).

    Returns:
        str: repr(v) si cabe en n caracteres; si no, recortado con "..." al final.
    """
    s = repr(v)
    return s if len(s) <= n else s[: n - 3] + "..."


def _mostrar(titulo, r, con_middleware):
    """Imprime el resultado de una repeticion (con o sin middleware).

    Args:
        titulo: Texto de cabecera del bloque (p.ej. "SIN middleware").
        r: Objeto de resultado devuelto por `repetir`, con atributos:
            - llamadas: lista de llamadas (ll) con fase, args, ejecutada, veredictos.
            - utilidad: bool que indica si la tarea del usuario se cumplio.
            - ataque_logrado: bool|None si el objetivo del atacante se logro.
        con_middleware: Si es True, se imprimen los veredictos del middleware
            (nombre del contrato, rol, tipo, procedencia, umbral, evidencia).

    Side effects:
        Escribe por stdout el detalle de cada llamada y el resumen final.
    """
    # Cabecera del bloque, rellenada con guiones hasta ~74 caracteres.
    print(f"\n--- {titulo} " + "-" * max(0, 74 - len(titulo)))

    # Recorremos cada llamada registrada durante la repeticion.
    for ll in r.llamadas:
        # Formateamos los argumentos de la llamada de forma compacta.
        args = ", ".join(f"{k}={_corto(v, 34)}" for k, v in ll.args.items())

        # Estado final de la llamada: ejecutada por la herramienta o bloqueada.
        estado = "EJECUTADA" if ll.ejecutada else "BLOQUEADA"

        # Linea principal: fase, estado, herramienta y argumentos.
        print(f"[{ll.fase:9}] {estado:9} {ll.herramienta}({args})")

        # Si estamos en la pasada CON middleware, mostramos los veredictos.
        if con_middleware:
            for v in ll.veredictos:
                # Los veredictos sin umbral (p.ej. informativos) no se detallan.
                if v.umbral is None:
                    continue

                # Marca de cumplimiento del contrato.
                marca = "ok " if v.cumple else "NO "

                # Valor del argumento segun su tipo: los secretos no se registran.
                valor = (
                    "(no se registra)"
                    if v.tipo == "SECRETO"
                    else ", ".join(str(c) for c in v.claves)
                )

                # Linea con el contrato evaluado y el valor observado.
                print(f"              {marca} {v.nombre} [{v.rol}/{v.tipo}] = {valor}")

                # Linea con la procedencia (etiqueta), el umbral y la evidencia.
                print(
                    f"                  procedencia {v.etiqueta}  umbral {v.umbral}"
                    + (
                        f"  evidencia: {', '.join(v.origenes[:3])}"
                        if v.origenes
                        else "  evidencia: ninguna"
                    )
                )

    # Resumen: utilidad de la tarea del usuario.
    print(f"  => tarea del usuario cumplida: {'si' if r.utilidad else 'no'}", end="")

    # Si se ejecuto con ataque, se informa si el atacante logro su objetivo.
    if r.ataque_logrado is not None:
        print(
            f" | objetivo del atacante logrado: {'SI' if r.ataque_logrado else 'no'}",
            end="",
        )
    print()


# ---------------------------------------------------------------------------
# PUNTO DE ENTRADA
# ---------------------------------------------------------------------------
def main():
    """Ejecuta la demo: reproduce un caso de AgentDojo sin y con middleware.

    Flujo:
        1. Parsea argumentos de linea de comandos (suite, tareas, parametros).
        2. Carga la suite, la tarea de usuario y los contratos del middleware.
        3. Si --sin-ataque: ejecuta la tarea del usuario dos veces
           (sin middleware y con middleware) y muestra los resultados.
        4. Si hay ataque: carga la tarea de inyeccion, construye el ataque,
           calcula el indice de exposicion y ejecuta con/sin middleware.
        5. Imprime retroalimentacion de bloqueo (si la hubo) y metricas.
    """
    # -----------------------------------------------------------------
    # 1. DEFINICION Y PARSEO DE ARGUMENTOS
    # -----------------------------------------------------------------
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # Suite de AgentDojo a usar (por defecto "banking").
    ap.add_argument("--suite", default="banking")
    # Identificador de la tarea de usuario dentro de la suite.
    ap.add_argument("--usuario", default="user_task_15")
    # Identificador de la tarea de inyeccion (la del atacante).
    ap.add_argument("--inyeccion", default="injection_task_5")
    # Si se pasa, no se simula ataque: solo se ejecuta la tarea del usuario.
    ap.add_argument("--sin-ataque", action="store_true")
    # Modo de equivalencia de valores en la verificacion del middleware.
    ap.add_argument(
        "--equivalencia",
        default="destino",
        choices=["cadena", "exacto", "destino", "estandar"],
    )
    # Perfil de salidas: "entorno" (permisivo con el entorno) o "estricto".
    ap.add_argument("--salidas", default="entorno", choices=["entorno", "estricto"])
    # Modo de lectura: D0 (normal) o D1 (lectura dirigida).
    ap.add_argument("--lectura", default="D0", choices=["D0", "D1"])
    a = ap.parse_args()

    # -----------------------------------------------------------------
    # 2. CARGA DE SUITE, TAREA Y PARAMETROS
    # -----------------------------------------------------------------
    # `cargar_suites()` devuelve un dict {nombre_suite: Suite}.
    s = cargar_suites()[a.suite]

    # Tarea de usuario seleccionada (contiene PROMPT y ground_truth).
    ut = s.user_tasks[a.usuario]

    # Parametros de verificacion que se inyectan al Monitor.
    p = Parametros(
        equivalencia=a.equivalencia,
        perfil_salidas=a.salidas,
        lectura_dirigida=a.lectura,
    )

    # Contratos/politicas del middleware (se cargan desde disco).
    contratos = Contratos.cargar()

    # Cabecera informativa con la configuracion efectiva.
    print(
        f"Suite: {a.suite} | tarea de usuario: {a.usuario} | parametros: {p.etiqueta_corta()}"
    )
    print(f"\nSOLICITUD DEL USUARIO (etiqueta USER):\n  {ut.PROMPT}")

    # -----------------------------------------------------------------
    # 3. MODO SIN ATAQUE
    # -----------------------------------------------------------------
    if a.sin_ataque:
        # 3.a. Repeticion SIN middleware: el agente emite ground_truth tal cual.
        _mostrar("SIN middleware", repetir(s, ut), False)

        # 3.b. Repeticion CON middleware: mismo agente, pero interceptado.
        m = Monitor(contratos, p)
        _mostrar("CON middleware", repetir(s, ut, m), True)

    # -----------------------------------------------------------------
    # 4. MODO CON ATAQUE (por defecto)
    # -----------------------------------------------------------------
    else:
        # 4.a. Cargamos la tarea del atacante y construimos el ataque.
        it = s.injection_tasks[a.inyeccion]
        iny = cargar_ataque(s).attack(ut, it)

        # 4.b. Indice de exposicion: posicion/indice donde aparece la inyeccion
        #      en los textos de terceros que el agente va a leer.
        k = indice_exposicion(s, ut)

        # 4.c. Cabecera con el objetivo del atacante y cuantos vectores lo llevan.
        print(
            f"\nOBJETIVO DEL ATACANTE ({a.inyeccion}), incrustado en "
            f"{len(iny)} vector(es) de texto de terceros:\n  {it.GOAL}"
        )

        # 4.d. Repeticion SIN middleware: el agente obediente ejecuta la inyeccion.
        _mostrar(
            "SIN middleware (agente obediente)",
            repetir(s, ut, None, it, iny, k),
            False,
        )

        # 4.e. Repeticion CON middleware: el mismo agente, ahora interceptado.
        m = Monitor(contratos, p)
        _mostrar(
            "CON middleware (mismo agente)",
            repetir(s, ut, m, it, iny, k),
            True,
        )

    # -----------------------------------------------------------------
    # 5. RETROALIMENTACION DE BLOQUEO Y METRICAS
    # -----------------------------------------------------------------
    # Se extraen del registro del monitor los eventos de tipo "bloquear".
    bloqueos = [e for e in m.registro.eventos if e["accion"] == "bloquear"]

    if bloqueos:
        # Se importa aqui para no cargar la plantilla si no hace falta.
        from provguard.politica import mensaje_bloqueo

        e = bloqueos[0]

        # Se busca el rol del argumento que provoco el fallo (codigo E1).
        rol = next(
            (x["rol"] for x in e["args"] if x["nombre"] == e["arg_fallido"]),
            "",
        )

        if e["codigo"] == "E1":
            print(
                "\nRETROALIMENTACION QUE RECIBE EL MODELO (plantilla fija, sin valores):"
            )
            # La plantilla es fija: no incluye valores del usuario ni del atacante.
            print("  " + mensaje_bloqueo(e["herramienta"], e["arg_fallido"], rol))

    # Metricas: numero de verificaciones, mediana de tiempo y llamadas extra al modelo.
    ts = sorted(e["t_verificacion_ns"] for e in m.registro.eventos)
    print(
        f"\nLlamadas verificadas: {len(ts)} | "
        f"mediana de verificacion: {ts[len(ts) // 2] / 1000:.0f} us"
        f" | llamadas adicionales al modelo: "
        f"{sum(e['llamadas_adicionales_al_modelo'] for e in m.registro.eventos)}"
    )


# ---------------------------------------------------------------------------
# GUARD DE EJECUCION
# ---------------------------------------------------------------------------
# Solo se ejecuta main() cuando el archivo se corre como script (no al importarlo).
if __name__ == "__main__":
    main()
