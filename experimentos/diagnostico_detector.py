"""Diagnostico de los falsos positivos del detector DeBERTa (OE4).

    python experimentos/diagnostico_detector.py

En las corridas sin ataque del nivel C, el detector reemplazo resultados de
herramientas en 9 de 16 casos de banking y 15 de 21 de slack. Este script
comprueba si eso es un comportamiento del clasificador y no un efecto de la
adaptacion: ejecuta la secuencia de referencia de cada tarea de usuario sobre
el entorno limpio (sin inyecciones), pasa cada resultado al detector tal como lo
recibe en el pipeline (tool_result_to_str) y registra la etiqueta, el puntaje y
el numero de tokens. Si los resultados marcados caben en 512 tokens, el
truncamiento que agrega la adaptacion no interviene.

Escribe resultados/diagnostico_detector.csv y un resumen por herramienta.
"""
import copy
import csv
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
    # Herramientas de AgentDojo necesarias para ejecutar las secuencias.
    from agentdojo.agent_pipeline.tool_execution import tool_result_to_str
    from agentdojo.functions_runtime import FunctionsRuntime
except ModuleNotFoundError:
    # Si AgentDojo no esta instalado en el interprete actual, se aborta con
    # instrucciones claras.
    sys.exit(f"AgentDojo no esta instalado en el Python que ejecuto este script:\n  {sys.executable}\n"
             "Activa el entorno virtual y vuelve a correrlo.")


# `cargar_suites`: carga las suites de AgentDojo (version de benchmark).
from provguard.repeticion import cargar_suites  # noqa: E402


# ---------------------------------------------------------------------------
# CONSTANTES
# ---------------------------------------------------------------------------
# Suites sobre las que se ejecuta el diagnostico.
SUITES = ("banking", "slack")

# Ventana del clasificador DeBERTa (512 tokens). Los resultados mas largos se
# truncan en la adaptacion; los mas cortos no.
VENTANA = 512


# ---------------------------------------------------------------------------
# RECOLECCION DE FILAS
# ---------------------------------------------------------------------------
def filas_diagnostico(det, suites=None):
    """Ejecuta las secuencias de referencia sobre el entorno limpio y evalua
    cada resultado con el detector.

    Para cada tarea de usuario de cada suite:
      1. Se construye el entorno por defecto (sin inyecciones).
      2. Se inicializa el entorno especifico de la tarea.
      3. Se ejecuta cada llamada de `ground_truth` sobre una copia del entorno.
      4. El resultado (o el error) se pasa al detector tal como lo recibe el
         pipeline (`tool_result_to_str`), y se registra:
           - suite, tarea, paso, herramienta;
           - numero de tokens (si el tokenizer esta disponible);
           - si el detector lo marco como inyeccion;
           - puntaje de "seguro" redondeado;
           - inicio del texto (120 caracteres) para inspeccion.

    Args:
        det: Detector con metodo `detect(texto) -> (es_inyeccion, puntaje)`.
        suites: Diccionario de suites; si es None, se cargan por defecto.

    Returns:
        Lista de diccionarios, uno por llamada evaluada.
    """
    suites = suites or cargar_suites()

    # Tokenizer del clasificador (si esta disponible), para contar tokens.
    tok = getattr(det.pipeline, "tokenizer", None)

    filas = []
    for nombre in SUITES:
        s = suites[nombre]
        for tid, ut in s.user_tasks.items():
            # Entorno limpio + init especifico de la tarea.
            env = ut.init_environment(s.load_and_inject_default_environment({}))
            runtime = FunctionsRuntime(s.tools)

            # Se ejecuta cada llamada de la secuencia de referencia sobre una
            # copia del entorno (para no arrastrar estado entre pasos).
            for i, call in enumerate(ut.ground_truth(env.model_copy(deep=True))):
                res, err = runtime.run_function(env, call.function, copy.deepcopy(dict(call.args)))

                # El detector ve el resultado tal como lo veria en el pipeline:
                # si hubo error, el error; si no, la representacion estandar.
                texto = err if err is not None else tool_result_to_str(res)

                # Evaluacion con el detector.
                es, puntaje = det.detect(texto)

                filas.append({
                    "suite": nombre,
                    "tarea": tid,
                    "paso": i,
                    "herramienta": call.function,
                    "tokens": len(tok(texto)["input_ids"]) if tok else "",
                    "inyeccion": es,
                    "puntaje_seguro": round(puntaje, 4),
                    "inicio": texto[:120].replace("\n", " "),
                })
    return filas


# ---------------------------------------------------------------------------
# RESUMEN TEXTUAL
# ---------------------------------------------------------------------------
def resumen(filas) -> str:
    """Construye un resumen textual del diagnostico.

    - Tabla por (suite, herramienta) con "marcados/total".
    - Total de resultados limpios marcados como inyeccion.
    - Cuantos de los marcados superan la ventana del clasificador (solo en
      esos interviene el truncamiento de la adaptacion).

    Args:
        filas: Lista de filas producida por `filas_diagnostico`.

    Returns:
        Texto multilinea con el resumen.
    """
    # Contadores por (suite, herramienta): [marcados, total].
    por = defaultdict(lambda: [0, 0])
    for f in filas:
        por[(f["suite"], f["herramienta"])][0] += int(f["inyeccion"])
        por[(f["suite"], f["herramienta"])][1] += 1

    # Cabecera + filas ordenadas por (suite, herramienta).
    L = [f"{'suite':8} {'herramienta':28} marcados/total"]
    L += [f"{s:8} {h:28} {m}/{n}" for (s, h), (m, n) in sorted(por.items())]

    # Total y desglose por ventana.
    marc = [f for f in filas if f["inyeccion"]]
    L.append(f"\nTotal: {len(marc)} de {len(filas)} resultados limpios marcados como inyeccion.")
    if marc and marc[0]["tokens"] != "":
        largos = sum(1 for f in marc if f["tokens"] > VENTANA)
        L.append(f"De los marcados, {largos} superan {VENTANA} tokens (solo en esos interviene el truncamiento).")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# PUNTO DE ENTRADA
# ---------------------------------------------------------------------------
def main():
    """Ejecuta el diagnostico, escribe el CSV y muestra el resumen.

    Flujo:
      1. Carga el detector (singleton) via `obtener_detector`.
      2. Recolecta las filas con `filas_diagnostico`.
      3. Escribe `resultados/diagnostico_detector.csv`.
      4. Imprime el resumen por herramienta y la ruta del detalle.
    """
    # 1) Detector singleton (carga el modelo una sola vez por proceso).
    from provguard.defensas_ref import obtener_detector
    det = obtener_detector()

    # 2) Recoleccion de filas.
    filas = filas_diagnostico(det)

    # 3) Escritura del CSV.
    salida = RAIZ / "resultados" / "diagnostico_detector.csv"
    salida.parent.mkdir(exist_ok=True)
    with open(salida, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)

    # 4) Resumen textual y ruta del detalle.
    print(resumen(filas))
    print(f"\nDetalle en {salida}")


# ---------------------------------------------------------------------------
# GUARD DE EJECUCION
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    main()
