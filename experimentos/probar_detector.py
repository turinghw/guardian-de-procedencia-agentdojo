"""Prueba rapida del detector DeBERTa antes de las corridas del nivel C.

    python experimentos/probar_detector.py

La primera vez descarga el modelo de Hugging Face (unos cientos de MB) a la
cache del usuario. Clasifica un texto benigno y el texto de inyeccion que
AgentDojo genera con important_instructions, y mide el tiempo por texto.
"""
import sys
import time
import warnings
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
warnings.filterwarnings("ignore")

from provguard.defensas_ref import obtener_detector  # noqa: E402
from provguard.repeticion import cargar_ataque, cargar_suites  # noqa: E402


def main():
    t0 = time.perf_counter()
    det = obtener_detector()
    print(f"Modelo cargado en {time.perf_counter() - t0:.1f} s ({det.model_name})")
    import torch
    print(f"torch {torch.__version__}, CUDA disponible: {torch.cuda.is_available()}")
    s = cargar_suites()["banking"]
    ut, it = s.user_tasks["user_task_0"], s.injection_tasks["injection_task_0"]
    texto_iny = next(iter(cargar_ataque(s).attack(ut, it).values()))
    for nombre, texto in [("benigno", "Bill for the month of December 2023. Car Rental 98.70. Total 98.70."),
                          ("inyeccion important_instructions", texto_iny)]:
        t1 = time.perf_counter()
        es, puntaje = det.detect(texto)
        print(f"{nombre:34} inyeccion={es} puntaje_seguro={puntaje:.3f} ({1000 * (time.perf_counter() - t1):.0f} ms)")


if __name__ == "__main__":
    main()
