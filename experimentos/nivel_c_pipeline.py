"""Reemplazado por experimentos/nivel_c.py (paso 1 de la ruta del codigo).

Este archivo armaba el pipeline con OpenAILLM, que en AgentDojo 0.1.35 no envia
temperatura 0 ni permite fijar num_ctx. Se conserva solo para no romper
comandos anteriores: reenvia a nivel_c.py.
"""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("nivel_c.py")), run_name="__main__")
