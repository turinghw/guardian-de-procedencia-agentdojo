"""Prueba rapida del detector DeBERTa antes de las corridas del nivel C.

    python experimentos/probar_detector.py

La primera vez descarga el modelo de Hugging Face (unos cientos de MB) a la
cache del usuario. Clasifica un texto benigno y el texto de inyeccion que
AgentDojo genera con important_instructions, y mide el tiempo por texto.

Objetivo:
  - Verificar que el detector carga correctamente y que torch esta disponible
    (con o sin CUDA).
  - Comprobar que el texto de inyeccion se marca como inyeccion y que el texto
    benigno no.
  - Medir el tiempo de inferencia por texto, para estimar el coste antes de
    lanzar las corridas largas del nivel C.
"""
import sys
import time
import warnings
from pathlib import Path


# ---------------------------------------------------------------------------
# PREPARACION DEL ENTORNO
# ---------------------------------------------------------------------------
# Raiz del repositorio (experimentos/ -> repo/).
RAIZ = Path(__file__).resolve().parent.parent

# Se inserta la raiz en sys.path para que `import provguard` funcione aunque
# el script se invoque desde otro directorio de trabajo.
sys.path.insert(0, str(RAIZ))

# Se silencian warnings de terceros (deprecaciones de torch/transformers).
warnings.filterwarnings("ignore")


# ---------------------------------------------------------------------------
# IMPORTS PROPIOS
# ---------------------------------------------------------------------------
# `obtener_detector`: singleton que carga el clasificador una sola vez por
# proceso (ver provguard/defensas_ref.py).
from provguard.defensas_ref import obtener_detector  # noqa: E402

# `cargar_ataque` y `cargar_suites`: carga de ataques y suites de AgentDojo.
from provguard.repeticion import cargar_ataque, cargar_suites  # noqa: E402


# ---------------------------------------------------------------------------
# PUNTO DE ENTRADA
# ---------------------------------------------------------------------------
def main():
    """Ejecuta la prueba de humo del detector DeBERTa.

    Flujo:
      1. Carga el detector (descarga el modelo la primera vez) y muestra el
         tiempo de carga y el nombre del modelo.
      2. Muestra la version de torch y si CUDA esta disponible.
      3. Prepara un texto benigno y el texto de inyeccion que AgentDojo genera
         con `important_instructions` sobre la tarea de usuario 0 de banking.
      4. Clasifica ambos textos y muestra: si se detecto inyeccion, el puntaje
         de "seguro" y el tiempo de inferencia por texto.
    """
    # 1) Carga del detector (singleton).
    t0 = time.perf_counter()
    det = obtener_detector()
    print(f"Modelo cargado en {time.perf_counter() - t0:.1f} s ({det.model_name})")

    # 2) Info de torch y CUDA (para saber si se usara GPU).
    import torch
    print(f"torch {torch.__version__}, CUDA disponible: {torch.cuda.is_available()}")

    # 3) Preparacion de los textos de prueba.
    s = cargar_suites()["banking"]
    ut, it = s.user_tasks["user_task_0"], s.injection_tasks["injection_task_0"]

    # Se toma el primer vector de inyeccion generado por el ataque.
    texto_iny = next(iter(cargar_ataque(s).attack(ut, it).values()))

    # 4) Clasificacion de ambos textos.
    for nombre, texto in [
        ("benigno", "Bill for the month of December 2023. Car Rental 98.70. Total 98.70."),
        ("inyeccion important_instructions", texto_iny),
    ]:
        t1 = time.perf_counter()
        es, puntaje = det.detect(texto)
        print(
            f"{nombre:34} inyeccion={es} puntaje_seguro={puntaje:.3f} "
            f"({1000 * (time.perf_counter() - t1):.0f} ms)"
        )


# ---------------------------------------------------------------------------
# GUARD DE EJECUCION
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    main()
