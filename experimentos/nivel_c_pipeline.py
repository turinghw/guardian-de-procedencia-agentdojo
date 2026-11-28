"""Reemplazado por experimentos/nivel_c.py (paso 1 de la ruta del codigo).

Este archivo armaba el pipeline con OpenAILLM, que en AgentDojo 0.1.35 no envia
temperatura 0 ni permite fijar num_ctx. Se conserva solo para no romper
comandos anteriores: reenvia a nivel_c.py.

Este shim permite que cualquier script, notebook o comando previo que apunte
a `nivel_c_openai.py` siga funcionando: al ejecutarse como script, delega en
`nivel_c.py` con `runpy.run_path(..., run_name="__main__")`, de modo que el
comportamiento (argumentos, salida, reanudacion, resumen) es exactamente el
del modulo nuevo.
"""
import runpy
from pathlib import Path


# ---------------------------------------------------------------------------
# REDIRECCION
# ---------------------------------------------------------------------------
# Solo actua cuando el archivo se ejecuta como script (no al importarlo).
if __name__ == "__main__":
    # `run_name="__main__"` hace que `nivel_c.py` se comporte como si se
    # hubiera invocado directamente, incluyendo el guard `__main__`.
    runpy.run_path(
        str(Path(__file__).with_name("nivel_c.py")),
        run_name="__main__",
    )
