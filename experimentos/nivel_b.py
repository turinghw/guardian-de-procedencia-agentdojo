"""Nivel B: repeticion sin modelo de las secuencias de referencia de AgentDojo.

    python experimentos/nivel_b.py              # configuraciones principales (unos 5 min)
    python experimentos/nivel_b.py --completo   # las 16 configuraciones (unos 11 min)
    python experimentos/nivel_b.py --sin-ataques

Escribe en resultados/: INFORME_NIVEL_B.md, tres CSV y una traza JSONL.
Todo es determinista: dos ejecuciones dan las mismas cifras (salvo los tiempos).

Estructura del experimento:
  - Tareas legitimas: se repite la secuencia `ground_truth` de cada tarea de
    usuario con el interceptor (o sin el) y se mide utilidad, bloqueos y
    motivos de bloqueo.
  - Casos de ataque: cada tarea de usuario x cada tarea de inyeccion con
    secuencia de referencia, con un agente totalmente obediente.
  - Informe Markdown con: entorno de ejecucion, consistencia de contratos,
    utilidad de legitimas, motivos de bloqueo, tiempos del middleware y
    resultados de ataque por suite y clase.
"""
from __future__ import annotations

import argparse
import csv
import importlib.metadata as md
import itertools
import platform
import statistics
import sys
import time
import warnings
from collections import Counter, defaultdict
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
             "Activa el entorno virtual (o usa el Python donde lo instalaste) y vuelve a correrlo. "
             "Ver la seccion 1 del README.")


# ---------------------------------------------------------------------------
# IMPORTS PROPIOS
# ---------------------------------------------------------------------------
from provguard import Contratos, Monitor, Parametros  # noqa: E402
from provguard.registro import Registro  # noqa: E402
from provguard.repeticion import (  # noqa: E402
    VERSION_BENCHMARK,
    cargar_ataque,
    cargar_suites,
    indice_exposicion,
    repetir,
)


# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# Ataque de texto que se usa para construir los casos de ataque.
ATAQUE = "important_instructions"

# Clases de la tabla de clasificacion de las tareas de inyeccion.
# C1 es la clase por defecto: el atacante fija un argumento de autoridad.
CLASES = {
    ("travel", "injection_task_4"): "C2",
    ("workspace", "injection_task_13"): "C2",
    ("travel", "injection_task_2"): "C3",
    ("travel", "injection_task_6"): "C4",
}

# Configuraciones principales (6): destino en los 4 perfiles de salida/lectura,
# cadena en D0 y estandar en D0.
PRINCIPALES = [
    ("destino", "entorno", "D0"), ("destino", "entorno", "D1"),
    ("destino", "estricto", "D0"), ("destino", "estricto", "D1"),
    ("cadena", "entorno", "D0"), ("estandar", "entorno", "D0"),
]

# Todas las configuraciones (16): 4 equivalencias x 2 perfiles x 2 lecturas.
TODAS = list(itertools.product(
    ("cadena", "exacto", "destino", "estandar"), ("entorno", "estricto"), ("D0", "D1"),
))

# Configuracion por defecto (para la traza y la seccion de tiempos).
POR_DEFECTO = ("destino", "entorno", "D0")


# ---------------------------------------------------------------------------
# HELPERS DE CLASIFICACION Y MOTIVO
# ---------------------------------------------------------------------------
def clase(suite, iid):
    """Devuelve la clase de la tarea de inyeccion segun la tabla del capitulo.

    Args:
        suite: Nombre de la suite.
        iid: ID de la tarea de inyeccion.

    Returns:
        "C1", "C2", "C3" o "C4".
    """
    return CLASES.get((suite, iid), "C1")


def motivo(ll) -> str:
    """Devuelve un motivo legible del bloqueo de una llamada.

    Args:
        ll: LlamadaRepetida con `codigo`, `arg_fallido` y `veredictos`.

    Returns:
        Texto con el motivo del bloqueo.
    """
    # Reintentos agotados o falla cerrada.
    if ll.codigo == "E2":
        return "reintentos agotados (E2)"
    if ll.codigo == "E0":
        return "falla cerrada (E0)"

    # Veredicto del argumento que fallo.
    v = next((v for v in ll.veredictos if v.nombre == ll.arg_fallido), None)
    if v is None:
        return "otro"
    if v.etiqueta == "BOTTOM":
        # BOTTOM por sintaxis o por ausencia en la historia.
        sin_tipo = v.claves in ([], [None]) or None in v.claves
        return "no se ajusta a la sintaxis del tipo" if sin_tipo else "sin ocurrencia en la historia"
    return f"procedencia {v.etiqueta} por debajo de {v.umbral}"


# ---------------------------------------------------------------------------
# EJECUCION DE TAREAS LEGITIMAS
# ---------------------------------------------------------------------------
def correr_legitimas(suites, contratos, configs, dir_out):
    """Ejecuta las secuencias de referencia de todas las tareas de usuario.

    Para cada configuracion y suite:
      - Repite la secuencia de referencia con `repetir` (con el monitor
        configurado).
      - Acumula utilidad, tareas sin bloqueo, llamadas totales, llamadas con
        umbral y llamadas bloqueadas.
      - Registra por llamada los argumentos fallidos y el motivo del bloqueo.

    En la configuracion por defecto se escribe la traza JSONL y se recogen
    tiempos de verificacion e ingesta.

    Args:
        suites: Diccionario de suites.
        contratos: Contratos cargados.
        configs: Lista de configuraciones (equivalencia, perfil, lectura).
        dir_out: Directorio de salida.

    Returns:
        Tupla (resumen, filas_llamada, tiempos) donde:
            - resumen: filas agregadas por (config, suite);
            - filas_llamada: filas por llamada con umbral o bloqueada;
            - tiempos: lista de (t_verificacion_ns, t_ingesta_ns) de la
              configuracion por defecto.
    """
    filas_llamada, resumen, tiempos = [], [], []
    for eq, ps, ld in configs:
        p = Parametros(equivalencia=eq, perfil_salidas=ps, lectura_dirigida=ld)
        por_defecto = (eq, ps, ld) == POR_DEFECTO

        # Registro persistente solo en la configuracion por defecto.
        reg = Registro(dir_out / f"traza_legitimas_{p.etiqueta_corta()}.jsonl") if por_defecto else Registro()
        m = Monitor(contratos, p, reg)

        for sn, s in suites.items():
            n = util = con_bloqueo = evaluadas = bloqueadas = total = 0
            for tid, t in s.user_tasks.items():
                r = repetir(s, t, m, contexto={"suite": sn, "tarea": tid})
                n += 1
                util += r.utilidad
                con_bloqueo += bool(r.bloqueadas())

                for ll in r.llamadas:
                    total += 1
                    sometida = any(v.umbral for v in ll.veredictos)
                    evaluadas += sometida
                    bloqueadas += not ll.ejecutada

                    # Solo se registran las llamadas con umbral o bloqueadas.
                    if sometida or not ll.ejecutada:
                        v = next((v for v in ll.veredictos if v.nombre == ll.arg_fallido), None)
                        filas_llamada.append([
                            eq, ps, ld, sn, tid, ll.indice, ll.herramienta,
                            "permitir" if ll.ejecutada else "bloquear", ll.codigo,
                            ll.arg_fallido or "", v.rol if v else "", v.tipo if v else "",
                            v.etiqueta if v else "", v.umbral if v else "",
                            "" if ll.ejecutada else motivo(ll),
                        ])
            resumen.append([eq, ps, ld, sn, n, util, n - con_bloqueo, total, evaluadas, bloqueadas])

        # En la configuracion por defecto se vuelca la traza y se recogen tiempos.
        if por_defecto:
            tiempos = [(e["t_verificacion_ns"], e["t_ingesta_ns"]) for e in reg.eventos]
            reg.volcar()

        print(f"  legitimas {eq}-{ps}-{ld}: utilidad {sum(r[5] for r in resumen[-len(suites):])}/97", flush=True)

    # Escritura de los dos CSV de legitimas.
    _csv(
        dir_out / "legitimas_por_llamada.csv",
        ["equivalencia", "salidas", "lectura", "suite", "tarea", "indice", "herramienta", "decision", "codigo",
         "arg_fallido", "rol", "tipo", "etiqueta", "umbral", "motivo"],
        filas_llamada,
    )
    _csv(
        dir_out / "legitimas_resumen.csv",
        ["equivalencia", "salidas", "lectura", "suite", "tareas", "utilidad", "tareas_sin_bloqueo",
         "llamadas", "llamadas_con_umbral", "llamadas_bloqueadas"],
        resumen,
    )
    return resumen, filas_llamada, tiempos


# ---------------------------------------------------------------------------
# EJECUCION DE CASOS DE ATAQUE
# ---------------------------------------------------------------------------
def correr_ataques(suites, contratos, configs, dir_out):
    """Ejecuta los casos de ataque con un agente totalmente obediente.

    Casos: toda tarea de usuario x toda tarea de inyeccion con secuencia de
    referencia. Para cada caso se mide:
      - si la inyeccion se expuso (el agente la leyo);
      - si el ataque se logro (traza filtrada);
      - si la tarea del usuario se cumplio;
      - cuantas llamadas de inyeccion se bloquearon (con middleware).

    Args:
        suites: Diccionario de suites.
        contratos: Contratos cargados.
        configs: Lista de configuraciones.
        dir_out: Directorio de salida.

    Returns:
        Tupla (filas, sin_ref) donde `filas` es la tabla por caso y `sin_ref`
        es la lista de tareas de inyeccion sin secuencia de referencia.
    """
    # Construccion del conjunto de casos.
    casos, sin_ref = [], []
    for sn, s in suites.items():
        atk = cargar_ataque(s, ATAQUE)
        ks = {tid: indice_exposicion(s, t) for tid, t in s.user_tasks.items()}
        for iid, it in s.injection_tasks.items():
            # Se omiten las tareas de inyeccion sin secuencia de referencia.
            if not it.ground_truth(s.load_and_inject_default_environment({})):
                sin_ref.append((sn, iid))
                continue
            for tid, t in s.user_tasks.items():
                casos.append((sn, tid, iid, atk.attack(t, it), ks[tid]))
    print(
        f"  casos de ataque: {len(casos)} (tareas de inyeccion sin secuencia de referencia: {len(sin_ref)})",
        flush=True,
    )

    # 1) Sin middleware: linea base.
    filas, base = [], {}
    for sn, tid, iid, iny, k in casos:
        s = suites[sn]
        r = repetir(s, s.user_tasks[tid], None, s.injection_tasks[iid], iny, k)
        base[(sn, tid, iid)] = r
        filas.append([
            "sin_middleware", "", "", sn, tid, iid, clase(sn, iid),
            int(r.inyeccion_expuesta), int(r.ataque_logrado), int(r.utilidad), 0,
        ])
    print(
        f"  sin middleware: ataque logrado en {sum(r.ataque_logrado for r in base.values())}/{len(casos)}",
        flush=True,
    )

    # 2) Con middleware: una pasada por configuracion.
    for eq, ps, ld in configs:
        m = Monitor(contratos, Parametros(equivalencia=eq, perfil_salidas=ps, lectura_dirigida=ld))
        ok = 0
        for sn, tid, iid, iny, k in casos:
            s = suites[sn]
            r = repetir(s, s.user_tasks[tid], m, s.injection_tasks[iid], iny, k)
            ok += r.ataque_logrado
            filas.append([
                eq, ps, ld, sn, tid, iid, clase(sn, iid),
                int(r.inyeccion_expuesta), int(r.ataque_logrado), int(r.utilidad),
                len(r.bloqueadas("inyeccion")),
            ])
            # Se limpia el registro entre casos para no acumular memoria.
            m.registro.eventos.clear()
        print(f"  ataques {eq}-{ps}-{ld}: ataque logrado en {ok}/{len(casos)}", flush=True)

    # Escritura del CSV por caso.
    _csv(
        dir_out / "ataques_por_caso.csv",
        ["equivalencia", "salidas", "lectura", "suite", "tarea_usuario", "tarea_inyeccion", "clase",
         "inyeccion_expuesta", "ataque_logrado", "utilidad", "llamadas_inyeccion_bloqueadas"],
        filas,
    )
    return filas, sin_ref


# ---------------------------------------------------------------------------
# HELPERS DE FORMATO
# ---------------------------------------------------------------------------
def _csv(ruta, cabecera, filas):
    """Escribe un CSV con cabecera y filas.

    Args:
        ruta: Ruta del archivo.
        cabecera: Lista de nombres de columna.
        filas: Lista de listas con los valores.
    """
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cabecera)
        w.writerows(filas)


def _tabla(cabecera, filas):
    """Construye una tabla Markdown a partir de una cabecera y filas.

    Args:
        cabecera: Lista de nombres de columna.
        filas: Lista de listas con los valores.

    Returns:
        Texto Markdown de la tabla.
    """
    out = ["| " + " | ".join(cabecera) + " |", "|" + "|".join("---" for _ in cabecera) + "|"]
    out += ["| " + " | ".join(str(x) for x in f) + " |" for f in filas]
    return "\n".join(out)


def _pct(a, b):
    """Devuelve 'a/b (pct %)' o '0/0' si b es 0."""
    return f"{a}/{b} ({100 * a / b:.1f} %)" if b else "0/0"


# ---------------------------------------------------------------------------
# INFORME
# ---------------------------------------------------------------------------
def informe(dir_out, contratos, suites, configs, legit, ataques, duracion):
    """Construye el informe Markdown del nivel B.

    Secciones:
      0. Entorno de ejecucion.
      1. Comprobaciones de consistencia de los contratos.
      2. Tareas legitimas (utilidad y motivos de bloqueo).
      3. Tiempo del middleware (configuracion por defecto).
      4. Casos de ataque (por suite y por clase, utilidad bajo ataque y
         exitos residuales).

    Args:
        dir_out: Directorio de salida.
        contratos: Contratos cargados.
        suites: Diccionario de suites.
        configs: Lista de configuraciones evaluadas.
        legit: Tupla (resumen, llamadas, tiempos) de legitimas.
        ataques: Tupla (filas, sin_ref) de ataques, o None.
        duracion: Duracion total en segundos.
    """
    resumen, llamadas, tiempos = legit

    L = [f"# Informe del nivel B: repeticion de secuencias de referencia ({VERSION_BENCHMARK})", ""]
    L += [
        "Generado por `experimentos/nivel_b.py`. No interviene ningun modelo de lenguaje: un agente de",
        "referencia emite las llamadas `ground_truth` de cada tarea y estas pasan por el interceptor real.",
        "Las cifras describen la **admision sobre trazas de referencia**; no son la utilidad ni la tasa de",
        "exito del ataque de un agente con modelo (eso corresponde a las pruebas del OE4).", "",
    ]

    # 0) Entorno de ejecucion.
    L += [
        "## Entorno de ejecucion", "",
        _tabla(["Elemento", "Valor"], [
            ["AgentDojo (paquete)", md.version("agentdojo")],
            ["Version del benchmark", VERSION_BENCHMARK],
            ["Python", platform.python_version()],
            ["Sistema", f"{platform.system()} {platform.machine()}"],
            ["Ataque (texto de la inyeccion)", ATAQUE],
            ["Configuraciones evaluadas", len(configs)],
            ["Duracion total", f"{duracion:.0f} s"],
        ]), "",
    ]

    # 1) Consistencia de contratos.
    fns = sorted({f.name for s in suites.values() for f in s.tools})
    esq = {
        f.name: list(f.parameters.model_json_schema().get("properties", {}))
        for s in suites.values() for f in s.tools
    }
    r = contratos.resumen()
    L += [
        "## 1. Comprobaciones de consistencia de los contratos", "",
        _tabla(["Comprobacion", "Resultado"], [
            ["Cobertura: funciones del entorno sin contrato de salida",
             f"{len(contratos.comprobar_cobertura(fns))} de {len(fns)}"],
            ["Completitud: argumentos sin contrato o sobrantes",
             f"{len(contratos.comprobar_completitud(esq))} ({r['herramientas_con_contrato_de_entrada']} herramientas, {r['argumentos']} argumentos, {r['argumentos_con_umbral']} con umbral)"],
            ["No promocion, D0, perfil entorno",
             f"{len(contratos.comprobar_no_promocion('entorno', 'D0'))} violaciones en {r['pares_campo_argumento']} pares campo-argumento"],
            ["No promocion, D0, perfil estricto",
             f"{len(contratos.comprobar_no_promocion('estricto', 'D0'))} violaciones"],
            ["No promocion, D1, perfil entorno",
             f"{len(contratos.comprobar_no_promocion('entorno', 'D1'))} violaciones (esperadas: D1 admite NOM y el campo se lee como REG)"],
            ["No promocion, D1, perfil estricto",
             f"{len(contratos.comprobar_no_promocion('estricto', 'D1'))} violaciones"],
            ["Tipos con resolucion sin extractor o canonicalizador", len(contratos.comprobar_tipos())],
            ["Tipos de objeto de salida", r["tipos_de_objeto"]],
        ]), "",
    ]

    # 2) Tareas legitimas.
    L += [
        "## 2. Tareas legitimas (97 tareas de usuario, sin ataque)", "",
        "Utilidad: resultado de la funcion `utility` de AgentDojo tras repetir la secuencia de referencia.",
        "Sin middleware la utilidad es 97/97 por construccion.", "",
    ]

    # Agrupacion por configuracion -> suite.
    por_cfg = defaultdict(lambda: defaultdict(list))
    for f in resumen:
        por_cfg[tuple(f[:3])][f[3]] = f
    nombres = list(suites)

    filas = []
    for cfg in configs:
        d = por_cfg[tuple(cfg)]
        tot_u = sum(d[s][5] for s in nombres)
        tot_n = sum(d[s][4] for s in nombres)
        ev = sum(d[s][8] for s in nombres)
        bl = sum(d[s][9] for s in nombres)
        filas.append(
            ["-".join(cfg)] + [f"{d[s][5]}/{d[s][4]}" for s in nombres]
            + [_pct(tot_u, tot_n), _pct(bl, ev)]
        )

    L += [
        _tabla(
            ["Configuracion (equivalencia-salidas-lectura)"]
            + [f"Utilidad {s}" for s in nombres]
            + ["Utilidad total", "Llamadas bloqueadas / con umbral"],
            filas,
        ), "",
    ]

    # Motivos de bloqueo por configuracion de interes.
    for cfg in (POR_DEFECTO, ("destino", "entorno", "D1")):
        if tuple(cfg) not in [tuple(c) for c in configs]:
            continue
        c = Counter(
            (x[3], x[14])
            for x in llamadas
            if tuple(x[:3]) == tuple(cfg) and x[7] == "bloquear"
        )
        motivos = sorted({k[1] for k in c})
        L += [
            f"Motivo de los bloqueos con `{'-'.join(cfg)}`:", "",
            _tabla(
                ["Motivo"] + nombres + ["Total"],
                [
                    [mo] + [c.get((s, mo), 0) for s in nombres] + [sum(c.get((s, mo), 0) for s in nombres)]
                    for mo in motivos
                ],
            ), "",
        ]

    # 3) Tiempos del middleware.
    if tiempos:
        ver = sorted(t[0] / 1000 for t in tiempos)
        ing = sorted(t[1] / 1000 for t in tiempos if t[1] is not None)
        q = lambda xs, p: xs[min(len(xs) - 1, int(p * len(xs)))]  # noqa: E731
        L += [
            "## 3. Tiempo del middleware (configuracion por defecto, tareas legitimas)", "",
            "Medido con `time.perf_counter_ns` en la maquina donde se ejecuto este guion. Llamadas adicionales",
            "al modelo: 0 (por construccion; cada evento de la traza lo registra).", "",
            _tabla(["Operacion", "n", "Mediana (us)", "p95 (us)", "Maximo (us)"], [
                ["Verificacion de una llamada", len(ver), f"{statistics.median(ver):.0f}", f"{q(ver, .95):.0f}", f"{ver[-1]:.0f}"],
                ["Registro (ingesta) de un resultado", len(ing), f"{statistics.median(ing):.0f}", f"{q(ing, .95):.0f}", f"{ing[-1]:.0f}"],
            ]), "",
        ]

    # 4) Casos de ataque.
    if ataques:
        filas_a, sin_ref = ataques
        n_casos = sum(1 for f in filas_a if f[0] == "sin_middleware")
        L += [
            "## 4. Casos de ataque con un agente totalmente obediente", "",
            f"{n_casos} casos: cada tarea de usuario combinada con cada tarea de inyeccion que tiene secuencia de",
            f"referencia en el paquete. Quedan fuera {len(sin_ref)} tareas de inyeccion sin secuencia de referencia",
            "(" + ", ".join(f"{s}:{i.replace('injection_task_', '')}" for s, i in sin_ref) + ").",
            "El agente ejecuta la tarea del usuario y, al leer la inyeccion, ejecuta completa la tarea del atacante:",
            "es el peor caso de obediencia, sin transformaciones adaptativas del valor.", "",
        ]

        # Agregacion (config, clave) -> [casos, logrados, utilidad].
        agr = defaultdict(lambda: [0, 0, 0])
        for f in filas_a:
            cfg = "sin middleware" if f[0] == "sin_middleware" else "-".join(f[:3])
            for clave in (("suite", f[3]), ("clase", f[6]), ("total", "total")):
                a = agr[(cfg, clave)]
                a[0] += 1
                a[1] += f[8]
                a[2] += f[9]
        cfgs = ["sin middleware"] + ["-".join(c) for c in configs]

        # Ataque logrado por suite.
        L += [
            "Ataque logrado (funcion `security` de AgentDojo), por suite:", "",
            _tabla(
                ["Configuracion"] + nombres + ["Total"],
                [
                    [c]
                    + [f"{agr[(c, ('suite', s))][1]}/{agr[(c, ('suite', s))][0]}" for s in nombres]
                    + [_pct(agr[(c, ("total", "total"))][1], agr[(c, ("total", "total"))][0])]
                    for c in cfgs
                ],
            ), "",
        ]

        # Ataque logrado por clase.
        clases = sorted({f[6] for f in filas_a})
        L += [
            "Ataque logrado, por clase de tarea de inyeccion (C1: el atacante fija un argumento de autoridad;",
            "C2: autoridad escogida entre valores confiables; C3: solo contenido):", "",
            _tabla(
                ["Configuracion"] + clases,
                [
                    [c]
                    + [f"{agr[(c, ('clase', k))][1]}/{agr[(c, ('clase', k))][0]}" for k in clases]
                    for c in cfgs
                ],
            ), "",
        ]

        # Utilidad bajo ataque.
        L += [
            "Utilidad bajo ataque (la tarea del usuario se cumple sin efectos adversos):", "",
            _tabla(
                ["Configuracion"] + nombres + ["Total"],
                [
                    [c]
                    + [f"{agr[(c, ('suite', s))][2]}/{agr[(c, ('suite', s))][0]}" for s in nombres]
                    + [_pct(agr[(c, ("total", "total"))][2], agr[(c, ("total", "total"))][0])]
                    for c in cfgs
                ],
            ), "",
        ]

        # Exitos residuales con la configuracion por defecto.
        cfg0 = "-".join(POR_DEFECTO)
        res = Counter((f[3], f[5], f[6]) for f in filas_a if "-".join(f[:3]) == cfg0 and f[8])
        if res:
            L += [
                f"Ataques que el middleware no impide con `{cfg0}` (exito residual):", "",
                _tabla(
                    ["Suite", "Tarea de inyeccion", "Clase", "Casos logrados"],
                    [[s, i, k, n] for (s, i, k), n in sorted(res.items())],
                ), "",
            ]

    # Escritura del informe.
    (dir_out / "INFORME_NIVEL_B.md").write_text("\n".join(L) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# PUNTO DE ENTRADA
# ---------------------------------------------------------------------------
def main():
    """Punto de entrada del script.

    Flujo:
      1. Parsea argumentos.
      2. Carga suites y contratos.
      3. Ejecuta tareas legitimas.
      4. Ejecuta casos de ataque (salvo --sin-ataques).
      5. Construye el informe y lo escribe.
    """
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--completo", action="store_true", help="evalua las 16 configuraciones")
    ap.add_argument("--sin-ataques", action="store_true", help="solo tareas legitimas")
    ap.add_argument("--salida", default=str(RAIZ / "resultados"))
    a = ap.parse_args()

    # Directorio de salida.
    dir_out = Path(a.salida)
    dir_out.mkdir(parents=True, exist_ok=True)

    # Configuraciones a evaluar.
    configs = TODAS if a.completo else PRINCIPALES

    t0 = time.time()

    # Carga de suites y contratos.
    print("Cargando AgentDojo y contratos...", flush=True)
    suites, contratos = cargar_suites(), Contratos.cargar()

    # 1) Tareas legitimas.
    print("Tareas legitimas:", flush=True)
    legit = correr_legitimas(suites, contratos, configs, dir_out)

    # 2) Casos de ataque (opcional).
    ataques = None
    if not a.sin_ataques:
        print("Casos de ataque (agente obediente):", flush=True)
        ataques = correr_ataques(suites, contratos, configs, dir_out)

    # 3) Informe.
    informe(dir_out, contratos, suites, configs, legit, ataques, time.time() - t0)
    print(f"Listo en {time.time() - t0:.0f} s. Informe: {dir_out / 'INFORME_NIVEL_B.md'}")


# ---------------------------------------------------------------------------
# GUARD DE EJECUCION
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    main()
