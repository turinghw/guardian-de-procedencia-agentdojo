import sys
import warnings
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

warnings.filterwarnings("ignore")

from provguard import Contratos, Monitor, Parametros  # noqa: E402


@pytest.fixture(scope="session")
def contratos():
    return Contratos.cargar()


@pytest.fixture(scope="session")
def suites():
    from provguard.repeticion import cargar_suites
    return cargar_suites()


@pytest.fixture
def monitor(contratos):
    def _crear(**kw):
        return Monitor(contratos, Parametros(**kw))
    return _crear
