"""Configuracion de pytest y fixtures compartidas para los tests de provguard.

- Ajusta `sys.path` para que los tests puedan importar el paquete `provguard`
  desde el directorio raiz del repositorio, con independencia del directorio
  de invocacion de pytest.
- Silencia warnings (deprecaciones de terceros) para que la salida de los
  tests sea limpia.
- Define fixtures reutilizables:
    * `contratos`: Contratos cargados una sola vez por sesion.
    * `suites`:   Suites de AgentDojo cargadas una sola vez por sesion.
    * `monitor`:  Fabrica de Monitor con Parametros configurables por test.
"""
import sys
import warnings
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# AJUSTE DE SYS.PATH
# ---------------------------------------------------------------------------
# Directorio raiz del repositorio: dos niveles por encima de este archivo
# (tests/conftest.py -> repo/).
RAIZ = Path(__file__).resolve().parent.parent

# Se inserta la raiz al principio de sys.path para que `import provguard`
# funcione aunque pytest se lance desde otro directorio de trabajo.
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


# ---------------------------------------------------------------------------
# SILENCIAMIENTO DE WARNINGS
# ---------------------------------------------------------------------------
# Se silencian warnings (p.ej. deprecaciones de AgentDojo o transformers) para
# que la salida de los tests se centre en los fallos reales.
warnings.filterwarnings("ignore")


# ---------------------------------------------------------------------------
# IMPORT DEL PAQUETE BAJO TEST
# ---------------------------------------------------------------------------
# Se importa despues de ajustar sys.path para que la resolucion del paquete
# funcione correctamente.
from provguard import Contratos, Monitor, Parametros  # noqa: E402


# ---------------------------------------------------------------------------
# FIXTURES DE SESION (costosas de construir, compartidas por todos los tests)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def contratos():
    """Carga los contratos de entrada/salida una sola vez por sesion de pytest.

    Returns:
        Instancia de Contratos lista para usarse en cualquier test.
    """
    return Contratos.cargar()


@pytest.fixture(scope="session")
def suites():
    """Carga las suites de AgentDojo una sola vez por sesion de pytest.

    Se importa `cargar_suites` de forma diferida para no cargar AgentDojo
    (y sus dependencias pesadas) hasta que algun test lo necesite.

    Returns:
        Diccionario {nombre_suite: TaskSuite}.
    """
    from provguard.repeticion import cargar_suites
    return cargar_suites()


# ---------------------------------------------------------------------------
# FIXTURE DE FUNCION (fabrica de Monitor configurable por test)
# ---------------------------------------------------------------------------
@pytest.fixture
def monitor(contratos):
    """Devuelve una fabrica de Monitor con Parametros configurables.

    El fixture se ejecuta por test (scope por defecto "function") para que
    cada test pueda construir uno o varios Monitores con parametros distintos
    sin compartir estado. Los Contratos, en cambio, se reutilizan de la
    fixture de sesion.

    Args:
        contratos: Fixture de sesion con los contratos cargados.

    Returns:
        Funcion `_crear(**kw)` que construye un Monitor a partir de los
        parametros dados (equivalencia, perfil_salidas, lectura_dirigida,
        agregador, reintentos, max_campo, max_ngramas).
    """
    def _crear(**kw):
        # `kw` se pasa tal cual a Parametros; los valores no especificados
        # toman los defaults del dataclass (equivalencia="destino", etc.).
        return Monitor(contratos, Parametros(**kw))
    return _crear
