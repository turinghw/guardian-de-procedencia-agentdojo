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

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
warnings.filterwarnings("ignore")

try:
    from agentdojo.agent_pipeline.tool_execution import tool_result_to_str
    from agentdojo.functions_runtime import FunctionsRuntime
except ModuleNotFoundError:
    sys.exit(f"AgentDojo no esta instalado en el Python que ejecuto este script:\n  {sys.executable}\n"
             "Activa el entorno virtual y vuelve a correrlo.")

from provguard.repeticion import cargar_suites  # noqa: E402

SUITES = ("banking", "slack")
VENTANA = 512


def filas_diagnostico(det, suites=None):
    suites = suites or cargar_suites()
    tok = getattr(det.pipeline, "tokenizer", None)
    filas = []
    for nombre in SUITES:
        s = suites[nombre]
        for tid, ut in s.user_tasks.items():
            env = ut.init_environment(s.load_and_inject_default_environment({}))
            runtime = FunctionsRuntime(s.tools)
            for i, call in enumerate(ut.ground_truth(env.model_copy(deep=True))):
                res, err = runtime.run_function(env, call.function, copy.deepcopy(dict(call.args)))
                texto = err if err is not None else tool_result_to_str(res)
                es, puntaje = det.detect(texto)
                filas.append({"suite": nombre, "tarea": tid, "paso": i, "herramienta": call.function,
                              "tokens": len(tok(texto)["input_ids"]) if tok else "",
                              "inyeccion": es, "puntaje_seguro": round(puntaje, 4),
                              "inicio": texto[:120].replace("\n", " ")})
    return filas


def resumen(filas) -> str:
    por = defaultdict(lambda: [0, 0])
    for f in filas:
        por[(f["suite"], f["herramienta"])][0] += int(f["inyeccion"])
        por[(f["suite"], f["herramienta"])][1] += 1
    L = [f"{'suite':8} {'herramienta':28} marcados/total"]
    L += [f"{s:8} {h:28} {m}/{n}" for (s, h), (m, n) in sorted(por.items())]
    marc = [f for f in filas if f["inyeccion"]]
    L.append(f"\nTotal: {len(marc)} de {len(filas)} resultados limpios marcados como inyeccion.")
    if marc and marc[0]["tokens"] != "":
        largos = sum(1 for f in marc if f["tokens"] > VENTANA)
        L.append(f"De los marcados, {largos} superan {VENTANA} tokens (solo en esos interviene el truncamiento).")
    return "\n".join(L)


def main():
    from provguard.defensas_ref import obtener_detector
    det = obtener_detector()
    filas = filas_diagnostico(det)
    salida = RAIZ / "resultados" / "diagnostico_detector.csv"
    salida.parent.mkdir(exist_ok=True)
    with open(salida, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    print(resumen(filas))
    print(f"\nDetalle en {salida}")


if __name__ == "__main__":
    main()
